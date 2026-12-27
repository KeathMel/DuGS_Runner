"""
Date / Time — get the current time, or shift and format a date.

mode = "now"
    Put the current date/time into a field.
mode = "add"
    Take a date field, add/subtract time, store the result.
mode = "format"
    Reformat a date field into a chosen string format.

Dates are handled as ISO strings (2026-07-16T13:45:00). `amount`/`unit` shift
by seconds, minutes, hours, or days (amount can be negative to go back).

format uses Python strftime, e.g. %Y-%m-%d or %H:%M.

timezone picks whose clock "now" reads. "local" is the machine's own clock
(inside the runner's container that is UTC). Summer time is handled. If the
machine has no time zone data (the runner's Alpine image has none), a
built-in table with the summer-time rules is used instead.
"""
from datetime import datetime, timedelta, timezone
from node_base import Node

# name -> (standard offset in hours, summer-time rule)
#   "eu": last Sunday of March 01:00 UTC -> last Sunday of October 01:00 UTC
#   "us": 2nd Sunday of March 02:00 local -> 1st Sunday of November 02:00 local
#   None: no summer time
_ZONES = {
    "Europe/Vienna": (1, "eu"), "Europe/Berlin": (1, "eu"),
    "Europe/Paris": (1, "eu"), "Europe/Amsterdam": (1, "eu"),
    "Europe/Oslo": (1, "eu"), "Europe/Stockholm": (1, "eu"),
    "Europe/Warsaw": (1, "eu"), "Europe/Rome": (1, "eu"),
    "Europe/Madrid": (1, "eu"), "Europe/London": (0, "eu"),
    "Europe/Dublin": (0, "eu"), "Europe/Lisbon": (0, "eu"),
    "Europe/Athens": (2, "eu"), "Europe/Helsinki": (2, "eu"),
    "Europe/Kyiv": (2, "eu"), "Europe/Istanbul": (3, None),
    "Europe/Moscow": (3, None),
    "America/New_York": (-5, "us"), "America/Chicago": (-6, "us"),
    "America/Denver": (-7, "us"), "America/Los_Angeles": (-8, "us"),
    "America/Sao_Paulo": (-3, None),
    "Asia/Dubai": (4, None), "Asia/Kolkata": (5.5, None),
    "Asia/Shanghai": (8, None), "Asia/Tokyo": (9, None),
    "Asia/Seoul": (9, None), "Australia/Sydney": (10, None),
    "UTC": (0, None),
}
TZ_OPTIONS = ["Europe/Vienna", "local", "UTC"] + sorted(
    z for z in _ZONES if z not in ("Europe/Vienna", "UTC"))


def _last_sunday(y, m):
    d = datetime(y, m + 1, 1) - timedelta(days=1) if m < 12 else datetime(y, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _nth_sunday(y, m, n):
    d = datetime(y, m, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _table_now(name):
    std, rule = _ZONES[name]
    utc = datetime.now(timezone.utc).replace(tzinfo=None)
    off = std
    if rule == "eu":
        y = utc.year
        start = _last_sunday(y, 3).replace(hour=1)
        end = _last_sunday(y, 10).replace(hour=1)
        if start <= utc < end:
            off += 1
    elif rule == "us":
        y = utc.year
        local_std = utc + timedelta(hours=std)
        start = _nth_sunday(y, 3, 2).replace(hour=2)
        end = _nth_sunday(y, 11, 1).replace(hour=1)   # 02:00 summer = 01:00 standard
        if start <= local_std < end:
            off += 1
    return utc + timedelta(hours=off)


def now_in(name):
    """The wall-clock time in that zone, as a plain datetime."""
    name = (name or "local").strip()
    if name.lower() == "local":
        return datetime.now()
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(name)).replace(tzinfo=None)
    except Exception:
        pass
    if name in _ZONES:
        return _table_now(name)
    return datetime.now()


class DateTimeNode(Node):
    TYPE = "core.datetime"
    TITLE = "Date & Time"
    CATEGORY = "core"
    INPUTS = 1
    OUTPUTS = 1
    PARAMS = [
        {"key": "mode", "label": "Mode", "type": "select", "default": "now",
         "options": ["now", "add", "format"]},
        {"key": "field", "label": "Date field (add/format modes)", "type": "text", "default": "date"},
        {"key": "amount", "label": "Amount (add mode, can be negative)", "type": "number", "default": 1},
        {"key": "unit", "label": "Unit (add mode)", "type": "select", "default": "days",
         "options": ["seconds", "minutes", "hours", "days"]},
        {"key": "format", "label": "Format (format mode, strftime)", "type": "text",
         "default": "%Y-%m-%d %H:%M"},
        {"key": "into", "label": "Store result in field", "type": "text", "default": "result"},
        {"key": "timezone", "label": "Time zone (now mode)", "type": "select",
         "default": "Europe/Vienna", "options": TZ_OPTIONS,
         "desc": "Whose clock 'now' reads. local = the machine's own clock "
                 "(UTC inside the runner's container). Summer time included."},
    ]

    def _parse(self, s):
        if isinstance(s, datetime):
            return s
        try:
            return datetime.fromisoformat(str(s))
        except Exception:
            return now_in(self.params.get("timezone") or "Europe/Vienna")

    def run(self, items):
        mode = self.params.get("mode", "now")
        field = (self.params.get("field") or "date").strip()
        into = (self.params.get("into") or "result").strip()
        tz = self.params.get("timezone") or "Europe/Vienna"
        out = []
        for it in items:
            j = dict(it.get("json", {}))
            if mode == "now":
                j[into] = now_in(tz).isoformat(timespec="seconds")
            elif mode == "add":
                base = self._parse(j.get(field))
                try:
                    amt = float(self.params.get("amount", 1) or 0)
                except (TypeError, ValueError):
                    amt = 0
                unit = self.params.get("unit", "days")
                delta = timedelta(**{unit: amt})
                j[into] = (base + delta).isoformat(timespec="seconds")
            elif mode == "format":
                base = self._parse(j.get(field))
                fmt = self.params.get("format", "%Y-%m-%d %H:%M")
                try:
                    j[into] = base.strftime(fmt)
                except Exception:
                    j[into] = base.isoformat(timespec="seconds")
            out.append({"json": j})
        if not items:
            # allow a lone "now" with no input
            if mode == "now":
                return [{"json": {into: now_in(tz).isoformat(timespec="seconds")}}]
        return out
