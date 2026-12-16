"""Opt-in public model performance. Independent of sign-in and API keys."""

import http.client
import json
import math
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

from client import API, LIMIT, NoRedirect, display_text, list_value, object_value, unreadable
from i18n import tr


@dataclass(frozen=True)
class Reading:
    end: datetime
    samples: int | None = None
    tps: float | None = None
    first_token_seconds: float | None = None

    def fresh(self, now):
        return -300 <= now - self.end.timestamp() <= 900


def _timestamp(value):
    # Python 3.10 requires an explicit offset and three or six fractional digits.
    match = isinstance(value, str) and re.fullmatch(
        r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:[0-5]\d)", value)
    if not match:
        raise unreadable()
    stamp, fraction, zone = match.groups()
    try:
        return datetime.fromisoformat(stamp + "." + (fraction or "")[:6].ljust(6, "0") + zone.replace("Z", "+00:00"))
    except ValueError:
        raise unreadable() from None


def _metric(value):
    if type(value) in (float, int) and 0 <= value <= sys.float_info.max:
        return float(value)
    return None


def parse_reading(identifier, data):
    row = object_value(data)
    coverage = object_value(row.get("coverage"))
    start, end = _timestamp(coverage.get("start")), _timestamp(coverage.get("end"))
    if (row.get("model") != identifier or type(row.get("hours")) is not int
            or row["hours"] != 24 or start > end):
        raise unreadable()
    try:
        end = end.astimezone()
    except (OverflowError, OSError, ValueError):
        raise unreadable() from None
    if row.get("summary") is None:
        return Reading(end)
    summary = object_value(row["summary"])
    samples = summary.get("metric_sample_count")
    if type(samples) is not int or not 0 <= samples < 2**63:
        raise unreadable()
    if not samples:
        return Reading(end, samples)
    tps = _metric(summary.get("avg_tokens_per_sec"))
    first = _metric(summary.get("avg_ttft_ms"))
    return Reading(end, samples, tps, first / 1000 if first is not None else None)


def _valid_id(value):
    return isinstance(value, str) and value.strip() not in ("", ".", "..") and value.isprintable()


class SpeedApi:
    def __init__(self, origin=API):
        self.base = origin + "/api/v1/marketplace/models"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def _get(self, suffix=""):
        request = urllib.request.Request(self.base + suffix, headers={"Accept": "application/json"})
        try:
            with self.opener.open(request, timeout=12) as response:
                if response.status != 200:
                    raise unreadable()
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise unreadable()
            envelope = object_value(json.loads(raw))
        except urllib.error.HTTPError as error:
            error.close()
            raise unreadable() from None
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise unreadable() from None
        if type(envelope.get("code")) is not int or envelope["code"] != 0:
            raise unreadable()
        return envelope.get("data")

    def models(self):
        models = {}
        for group in list_value(self._get()):
            for item in list_value(object_value(group).get("models")):
                row = object_value(item)
                identifier = row.get("id")
                if not isinstance(identifier, str) or not isinstance(row.get("display_name"), str):
                    raise unreadable()
                if _valid_id(identifier) and identifier not in models:
                    name = " ".join(display_text(row["display_name"]).split())
                    models[identifier] = name or identifier
        return models

    def performance(self, identifier):
        if not _valid_id(identifier):
            raise unreadable()
        segment = urllib.parse.quote(identifier, safe="")
        return parse_reading(identifier, self._get(f"/{segment}/performance?hours=24"))


def _number(value):
    if value is None:
        return "—"
    if 0 < value < 0.1:
        return "<0.1"
    if value >= 1e9:
        return f"{value:.2g}"
    return f"{value:.1f}".removesuffix(".0")


class SpeedStore:
    """All state belongs to the UI thread. submit runs one GET and posts its result back."""

    def __init__(self, home, submit, changed, *, api=None, clock=time.monotonic):
        self.path = home / ".config" / "wikivibe" / "speed.json"
        self.submit = submit
        self.changed = changed
        self.api = api or SpeedApi()
        self.clock = clock
        self.enabled = self.busy = self.save_failed = self.catalog_failed = False
        self.selected = {}
        self.models = {}
        self.readings = {}
        self.failed = set()
        self._catalog_loaded = self._catalog_attempt = -math.inf
        self._attempts = {}
        self._visited = set()
        self._load()

    def _load(self):
        try:
            settings = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return
        if not isinstance(settings, dict) or not isinstance(settings.get("selected"), list):
            return
        if not all(_valid_id(item) for item in settings["selected"]):
            return
        self.selected = dict.fromkeys(settings["selected"])
        self.enabled = settings.get("enabled") is True

    def _save(self):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", delete=False) as file:
                temp = Path(file.name)
                try:
                    json.dump({"enabled": self.enabled, "selected": list(self.selected)}, file)
                    file.flush()
                    temp.replace(self.path)
                finally:
                    temp.unlink(missing_ok=True)
            self.save_failed = False
        except OSError:
            self.save_failed = True

    def set_enabled(self, enabled):
        self.enabled = enabled
        self._save()
        self.refresh()

    def set_selected(self, identifier, selected):
        if not self.enabled:
            return
        if selected:
            if identifier not in self.models:
                return
            self.selected[identifier] = None
        else:
            self.selected.pop(identifier, None)
        self._save()
        self.refresh()

    def refresh(self, force_catalog=False):
        if not self.enabled or self.busy:
            self.changed()
            return
        self._visited.clear()
        now = self.clock()
        expired = self.catalog_failed or now - self._catalog_loaded >= 3600
        if force_catalog or (expired and now - self._catalog_attempt >= 60):
            self._catalog_attempt = now
            self.busy = True
            self.submit(self.api.models, self._got_catalog)
            self.changed()
        else:
            self._next_model()

    def _got_catalog(self, models):
        self.catalog_failed = models is None
        if models is not None:
            self.models = models
            self._catalog_loaded = self.clock()
            self.failed.intersection_update(models)
            self._attempts = {key: when for key, when in self._attempts.items() if self._catalog_loaded - when < 60}
            self.readings = {key: value for key, value in self.readings.items() if key in models}
        self._next_model()

    def _next_model(self):
        # Never queue the whole selection: it can change during any request.
        self.busy = False
        if self.enabled and not self.catalog_failed:
            now = self.clock()
            for key in self.selected:
                if key not in self.models or key in self._visited or now - self._attempts.get(key, -math.inf) < 60:
                    continue
                self._visited.add(key)
                self._attempts[key] = now
                self.busy = True
                self.submit(partial(self.api.performance, key), partial(self._got_reading, key))
                break
        self.changed()

    def _got_reading(self, key, result):
        if result is None:
            self.failed.add(key)
        else:
            self.failed.discard(key)
            self.readings[key] = result
        self._next_model()

    def measurement(self, key, now):
        reading = self.readings.get(key)
        if self.catalog_failed or key in self.failed:
            status = tr("Update failed")
        elif reading is None:
            status = tr("Loading…")
        elif not reading.fresh(now):
            status = tr("Stale")
        elif not reading.samples:
            status = tr("No samples")
        else:
            status = ""
        tps = _number(reading.tps if not status else None)
        seconds = _number(reading.first_token_seconds if not status else None)
        text = tr("{tps} tok/s · TTFT {seconds} s", tps=tps, seconds=seconds)
        return f"{text} · {status}" if status else text

    def summary(self, now):
        if not self.enabled or not self.selected:
            return ""
        if not self.models and self.catalog_failed:
            return tr("Could not load the public model catalog.")
        lines = []
        for key in self.selected:
            if key not in self.models:
                continue
            name = self.models[key]
            if len(name) > 36:
                name = name[:35] + "…"
            line = f"{name}: {self.measurement(key, now)}"
            reading = self.readings.get(key)
            if reading:
                if reading.samples is not None:
                    line += f" · n={reading.samples}"
                line += reading.end.astimezone().strftime(" · %Y-%m-%d %H:%M")
            lines.append(line)
        return "\n".join(lines)
