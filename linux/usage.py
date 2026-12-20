"""Session-authenticated usage reports over inclusive local calendar dates."""

import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from client import ClientError, Unauthorized, display_text, unreadable
from i18n import tr


def _zone_names():
    yield os.getenv("TZ", "").removeprefix(":")
    try:
        yield str(Path("/etc/localtime").resolve())
    except (OSError, RuntimeError):
        pass
    try:
        yield Path("/etc/timezone").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        pass


def _local_zone():
    # The current UTC offset or abbreviation alone cannot describe a DST boundary.
    for name in _zone_names():
        if name.startswith("/"):
            name = name.partition("/zoneinfo/")[2]
        if name:
            try:
                return ZoneInfo(name)
            except (ValueError, ZoneInfoNotFoundError, OSError):
                continue
    return timezone.utc


def _amount(value):
    if type(value) not in (int, float):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def _count(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def _series(rows, label):
    if not isinstance(rows, list):
        return None
    pairs = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        name = row.get(label)
        cost = _amount(row.get("actual_cost"))
        if cost is None or not isinstance(name, str) or not name.strip() or name != display_text(name):
            return None
        pairs.append((name, cost))
    if label == "date":
        pairs.sort(key=lambda pair: pair[0])
    else:
        pairs.sort(key=lambda pair: pair[1], reverse=True)
    return pairs


def _get(account, session, zone, path, first, last, **filters):
    query = urlencode({"start_date": first.isoformat(), "end_date": last.isoformat(),
                       "timezone": str(zone), **filters})
    try:
        return account.api.panel("usage/" + path + "?" + query, session=session)
    except Unauthorized:
        raise  # Retry the whole report, not just the failed request.
    except ClientError:
        return {}  # Older servers may support only some of the panels.
    finally:
        if account.current is not session:
            raise ClientError(tr("The WikiVibe session changed. Refresh the report."))


def _forecast(wallet, totals):
    cost = _amount(totals.get("total_actual_cost"))
    if wallet is not None and cost is not None and cost > 0:
        return _amount(max(0, wallet.regular) / cost * 7)


def indicator_metrics(account, metrics):
    """One request per distinct calendar range, shared by hover and panel."""
    if not metrics or account.wallet is None:
        return {}
    zone = _local_zone()
    today = datetime.now(zone).date()

    def load(session):
        values = {}
        if metrics.intersection(('today', 'tokens', 'requests')):
            totals = _get(account, session, zone, 'stats', today, today)
            values.update(today=_amount(totals.get('total_actual_cost')),
                          requests=_count(totals.get('total_requests')),
                          tokens=_count(totals.get('total_tokens')))
        if 'month' in metrics:
            if today.day == 1 and 'today' in values:
                values['month'] = values['today']
            else:
                totals = _get(account, session, zone, 'stats', today.replace(day=1), today)
                values['month'] = _amount(totals.get('total_actual_cost'))
        if 'forecast' in metrics:
            totals = _get(account, session, zone, 'stats', today - timedelta(days=7), today - timedelta(days=1))
            values['forecast'] = _forecast(account.wallet, totals)
        return values

    return account.authorized(load)


def report(account, start: date, end: date, key_id=None):
    """Return actual spending, counts, charts and fractional days of regular balance.

    The forecast is always account-wide, independent of the selected keys.
    Unavailable fields are None; an empty series means confirmed no activity.
    """
    if start > end:
        raise ClientError(tr("The start date must not be after the end date."))
    if key_id is not None and type(key_id) is not int:
        raise unreadable()
    zone = _local_zone()
    today = datetime.now(zone).date()
    week = (today - timedelta(days=7), today - timedelta(days=1))

    def load(session):
        def get(path, first=start, last=end, **filters):
            return _get(account, session, zone, path, first, last, **filters)

        if key_id is None:
            return _combined_report(account, session, get, (start, end), week)
        totals = get("stats", api_key_id=key_id)

        forecast = None
        wallet = account.wallet
        if wallet is not None:
            baseline = get("stats", *week)
            forecast = _forecast(wallet, baseline)

        return {"cost": _amount(totals.get("total_actual_cost")),
                "requests": _count(totals.get("total_requests")),
                "tokens": _count(totals.get("total_tokens")),
                "forecast": forecast, "trend": None, "models": None}

    return account.authorized(load)


def _combined_report(account, session, get, period, week):
    # Report IDs include masked and inactive keys. Never retain their secrets.
    keys = {}
    def collect(scope):
        for row in account.api.key_rows(session, scope):
            if account.current is not session:
                raise ClientError(tr("The WikiVibe session changed. Refresh the report."))
            identifier = row.get('id')
            if type(identifier) is not int or identifier <= 0:
                raise unreadable()
            name = display_text(row.get('name')).strip()
            secret = row.get('key')
            if isinstance(secret, str) and secret:
                name = name.replace(secret, tr('[redacted]'))
            keys.setdefault(identifier, (scope, name))

    warnings = []
    for scope in ('team', 'personal'):
        try:
            collect(scope)
        except Unauthorized:
            raise
        except ClientError as error:
            if account.current is not session:
                raise
            label = 'Team keys: {error}' if scope == 'team' else 'Personal keys: {error}'
            warnings.append(tr(label, error=error))

    # Deleted keys still contribute to historical totals and charts.
    totals = get('stats')
    daily = get('dashboard/trend', granularity='day')
    models = get('dashboard/models')
    forecast = None
    if account.wallet is not None:
        baseline = totals if period == week else get('stats', *week)
        forecast = _forecast(account.wallet, baseline)
    result = {'cost': _amount(totals.get('total_actual_cost')),
              'requests': _count(totals.get('total_requests')),
              'tokens': _count(totals.get('total_tokens')),
              'forecast': forecast, 'trend': _series(daily.get('trend'), 'date'),
              'models': _series(models.get('models'), 'model')}
    if warnings:
        result['warning'] = '\n'.join(warnings)
    if keys:
        breakdown = []
        for identifier, (scope, name) in keys.items():
            row = get('stats', api_key_id=identifier)
            breakdown.append((identifier, scope, name, _amount(row.get('total_actual_cost')),
                              _count(row.get('total_requests')), _count(row.get('total_tokens'))))
        result['keys'] = sorted(breakdown, key=lambda row: (row[3] is None, -(row[3] or 0)))
    return result
