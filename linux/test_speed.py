import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from client import ClientError
from i18n import tr
from speed import Reading, SpeedApi, SpeedStore, parse_reading
from test_client import local_http, reply


COVERAGE = {"start": "2026-10-18T00:00:00.123456789Z", "end": "2026-10-19T02:00:00+02:00"}
END = datetime(2026, 10, 19, tzinfo=timezone.utc)
DATA = {"model": "first", "hours": 24, "coverage": COVERAGE}


class SpeedApiTests(unittest.TestCase):
    def test_public_gets_grouped_catalog_and_escaped_model_path(self):
        calls = []
        identifier = "team/a?b#c% d"

        def handle(req):
            calls.append((req.command, req.path, req.headers.get("Authorization"), req.headers.get("Cookie")))
            if len(calls) == 1:
                reply(req, [{"models": [{"id": "", "display_name": "Skip"},
                                        {"id": identifier, "display_name": "First"}]},
                            {"models": [{"id": identifier, "display_name": "Duplicate"},
                                        {"id": "second", "display_name": "Second"}]}])
            else:
                reply(req, dict(DATA, model=identifier, summary={"metric_sample_count": 4,
                                                               "avg_tokens_per_sec": 0, "avg_ttft_ms": 1250}))

        with local_http(handle) as origin:
            api = SpeedApi(origin)
            self.assertEqual(list(api.models().items()), [(identifier, "First"), ("second", "Second")])
            self.assertEqual(api.performance(identifier), Reading(END, 4, 0, 1.25))
        path = "/api/v1/marketplace/models"
        self.assertEqual(calls, [("GET", path, None, None),
                                 ("GET", path + "/team%2Fa%3Fb%23c%25%20d/performance?hours=24", None, None)])

    def test_redirect_is_not_followed(self):
        paths = []

        def handle(req):
            paths.append(req.path)
            if req.path == "/elsewhere":
                reply(req, [])
                return
            req.send_response(302)
            req.send_header("Location", "/elsewhere")
            req.end_headers()

        with local_http(handle) as origin, self.assertRaises(ClientError):
            SpeedApi(origin).models()
        self.assertEqual(paths, ["/api/v1/marketplace/models"])

    def test_http_and_envelope_errors_are_not_empty_catalogs(self):
        def handle(req):
            reply(req, value, status=status, code=code)

        with local_http(handle) as origin:
            api = SpeedApi(origin)
            for status, code, value in ((201, 0, []), (503, 0, []), (200, 1, []), (200, False, []),
                                        (200, 0, None), (200, 0, [{}]), (200, 0, [{"models": [1]}])):
                with self.subTest(status=status, code=code, value=value), self.assertRaises(ClientError):
                    api.models()

    def test_rejects_mismatched_response_invalid_coverage_and_sample_counts(self):
        for invalid in ({"model": "other"}, {"hours": 12}, {"hours": "24"}, {"coverage": {}},
                        {"coverage": dict(COVERAGE, end="2026-10-19T00:00:00")},
                        {"coverage": dict(COVERAGE, start="2026-10-19T00:00:01Z")},
                        {"coverage": dict(COVERAGE, end="2026-10-45T00:00:00Z")},
                        {"summary": {}}, {"summary": {"metric_sample_count": -1}},
                        {"summary": {"metric_sample_count": True}}):
            with self.subTest(invalid=invalid), self.assertRaises(ClientError):
                parse_reading("first", dict(DATA, **invalid))

    def test_no_samples_and_missing_values_are_not_zero(self):
        self.assertEqual(parse_reading("first", DATA), Reading(END))
        for count in (0, 2):
            summary = {"metric_sample_count": count}
            if count == 0:
                summary.update(avg_tokens_per_sec=0, avg_ttft_ms=500)
            self.assertEqual(parse_reading("first", dict(DATA, summary=summary)), Reading(END, count))
        for bad in (-1, float("nan"), float("inf"), "20", False, None):
            summary = dict(metric_sample_count=1, avg_tokens_per_sec=bad, avg_ttft_ms=0)
            self.assertEqual(parse_reading("first", dict(DATA, summary=summary)), Reading(END, 1, None, 0))
            summary.update(avg_tokens_per_sec=0, avg_ttft_ms=bad)
            self.assertEqual(parse_reading("first", dict(DATA, summary=summary)), Reading(END, 1, 0, None))

    def test_freshness_uses_coverage_not_fetch_time(self):
        reading = parse_reading("first", DATA)
        for age, expected in ((-301, False), (-300, True), (900, True), (901, False)):
            with self.subTest(age=age):
                self.assertEqual(reading.fresh(END.timestamp() + age), expected)


class SpeedStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.clock = 0
        self.pending = []
        self.calls = []
        self.catalog = {"first": "Alpha", "second": "Bravo", "third": "Charlie"}
        self.results = {"first": Reading(END, 4, 20, 1.5), "second": Reading(END, 2, 0.03, 0)}
        self.store = self.open_store()

    def open_store(self):
        return SpeedStore(self.home, self.submit, self.render, api=self, clock=lambda: self.clock)

    def models(self):
        self.calls.append("catalog")
        return self.catalog

    def performance(self, identifier):
        self.calls.append(identifier)
        return self.results[identifier]

    def render(self):
        self.tooltip = self.store.summary(END.timestamp())

    def submit(self, operation, done):
        self.assertFalse(self.pending, "parallel requests")
        self.pending.append((operation, done))

    def complete(self):
        operation, done = self.pending.pop()
        done(operation())

    def enable(self):
        self.store.set_enabled(True)
        self.complete()

    def test_opt_in_required_even_on_manual_refresh_and_malformed_settings(self):
        self.store.refresh(force_catalog=True)
        self.assertFalse(self.pending)
        path = self.store.path
        path.parent.mkdir(parents=True)
        for raw in ("{", "[]", '{"enabled":"true","selected":["first"]}',
                    '{"enabled":true,"selected":"first"}', '{"enabled":true,"selected":[null]}'):
            path.write_text(raw)
            self.store = self.open_store()
            self.store.refresh()
            self.assertFalse(self.pending)
        self.enable()
        self.assertEqual(self.calls, ["catalog"])
        self.assertFalse(self.pending)
        self.store.set_selected("unknown", True)
        self.assertFalse(self.pending)
        self.assertEqual(self.tooltip, "")

    def test_only_checks_current_selection_serially_and_stops_on_opt_out(self):
        self.enable()
        self.store.set_selected("first", True)
        self.store.set_selected("third", True)
        self.store.refresh(force_catalog=True)
        self.store.set_selected("third", False)
        self.store.set_selected("second", True)
        self.complete()
        self.assertIn("Alpha", self.tooltip)
        self.assertNotIn("Charlie", self.tooltip)
        self.complete()
        self.assertEqual(self.calls, ["catalog", "first", "second"])
        self.assertIn(tr("{tps} tok/s · TTFT {seconds} s", tps="<0.1", seconds="0"), self.tooltip)
        self.clock += 300
        self.store.refresh()
        self.store.set_enabled(False)
        self.complete()
        self.assertEqual(self.tooltip, "")
        self.assertFalse(self.pending)
        self.store = self.open_store()
        self.store.refresh()
        self.assertFalse(self.pending)
        self.assertEqual(list(self.store.selected), ["first", "second"])

    def test_cooldown_and_catalog_ttl(self):
        self.enable()
        self.store.set_selected("first", True)
        self.complete()
        self.clock = 59
        self.store.refresh(force_catalog=True)
        self.complete()
        self.assertFalse(self.pending)
        self.clock = 60
        self.store.refresh()
        self.complete()
        self.store.set_selected("first", False)
        self.clock = 3658
        self.store.refresh()
        self.assertFalse(self.pending)
        self.clock += 1
        self.store.refresh()
        self.complete()
        self.assertEqual(self.calls, ["catalog", "first", "catalog", "first", "catalog"])

    def test_catalog_removal_and_explicit_empty_selection_survive_restart(self):
        self.enable()
        self.store.set_selected("first", True)
        self.complete()
        self.assertEqual(json.loads(self.store.path.read_text()), {"enabled": True, "selected": ["first"]})
        self.catalog = {"second": "Bravo"}
        self.store = self.open_store()
        self.store.refresh()
        self.complete()
        self.assertIn("first", self.store.selected)
        self.assertFalse(self.pending)
        self.assertEqual(self.tooltip, "")
        self.store.set_selected("first", False)
        self.store = self.open_store()
        self.store.refresh()
        self.complete()
        self.assertFalse(self.store.selected)
        self.assertFalse(self.pending)

    def test_partial_failure_age_and_catalog_failure_hide_both_metrics(self):
        self.enable()
        self.store.set_selected("first", True)
        self.store.set_selected("second", True)
        self.complete()
        self.complete()
        fresh = tr("{tps} tok/s · TTFT {seconds} s", tps="20", seconds="1.5")
        blank = tr("{tps} tok/s · TTFT {seconds} s", tps="—", seconds="—")
        self.assertIn(fresh, self.tooltip)
        self.assertIn("n=4", self.tooltip)
        self.assertIn(END.astimezone().strftime("%Y-%m-%d %H:%M"), self.tooltip)
        stale = self.store.summary(END.timestamp() + 901)
        self.assertEqual(stale.count(blank), 2)
        self.assertIn(tr("Stale"), stale)
        self.results["first"] = None
        self.results["second"] = Reading(END, 3, 42, 0.6)
        self.clock += 300
        self.store.refresh()
        self.complete()
        self.complete()
        self.assertIn(blank, self.tooltip)
        self.assertIn(tr("Update failed"), self.tooltip)
        self.assertNotIn(fresh, self.tooltip)
        self.assertIn("42", self.tooltip)
        self.catalog = None
        self.store.refresh(force_catalog=True)
        self.complete()
        self.assertEqual(self.tooltip.count(blank), 2)
        self.assertFalse(self.pending)
        self.catalog = {"first": "Alpha"}
        self.results["first"] = Reading(END, 4, 20, 1.5)
        self.clock += 60
        self.store.refresh()
        self.complete()
        self.complete()
        self.assertIn(fresh, self.tooltip)
        self.assertNotIn("Bravo", self.tooltip)

    def test_failed_save_is_visible_and_never_grants_opt_in_on_restart(self):
        (self.home / ".config").touch()
        self.enable()
        self.assertTrue(self.store.save_failed)
        self.assertFalse(self.open_store().enabled)
