"""Dates: date_to_string, date_to_long_string, date_to_xmlschema, date_to_rfc822.

A date with a UTC offset keeps it. One without is in the time zone of the
machine that builds the site. Like Liquid's `date`, these return anything
that isn't a date unchanged.
"""
import datetime as dt
from email.utils import format_datetime

from dateutil import parser  # python-liquid depends on it

from .values import is_nil


def register_filters(env):
    env.filters["date_to_string"] = lambda value, kind=None, style=None: _to_string(value, "%b", kind, style)
    env.filters["date_to_long_string"] = lambda value, kind=None, style=None: _to_string(value, "%B", kind, style)
    env.filters["date_to_xmlschema"] = date_to_xmlschema
    env.filters["date_to_rfc822"] = date_to_rfc822

    # python-liquid 3's `date` ignores dates without a time, which is what
    # `date: 2026-12-29` in front matter is.
    liquid_date = env.filters["date"]

    def date(*args, **kwargs):
        return liquid_date(*(_add_time(arg) for arg in args), **kwargs)

    # Keep the attributes python-liquid 2 uses to decide what to pass.
    date.__dict__.update(liquid_date.__dict__)
    date.__wrapped__ = liquid_date
    env.filters["date"] = date


def _add_time(value):
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return dt.datetime.combine(value, dt.time.min)
    return value


def _parse(value) -> dt.datetime | None:
    value = _add_time(value)
    if isinstance(value, dt.datetime):
        return value
    if is_nil(value) or isinstance(value, bool):
        return None
    text = str(value).strip()
    try:
        if text.lower() in ("now", "today"):
            return dt.datetime.now()
        if text.isdecimal():
            return dt.datetime.fromtimestamp(int(text))
        return parser.parse(text) if text else None
    except (ValueError, OverflowError, OSError):
        return None


def _to_string(value, month: str, kind, style):
    date = _parse(value)
    if date is None:
        return value
    if kind != "ordinal":
        return date.strftime(f"%d {month} %Y")
    day = f"{date.day}{_ordinal(date.day)}"
    return date.strftime(f"{month} {day}, %Y" if style == "US" else f"{day} {month} %Y")


def _ordinal(day: int) -> str:
    if day in (11, 12, 13):
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def _with_offset(date: dt.datetime) -> dt.datetime:
    return date if date.tzinfo else date.astimezone()


def date_to_xmlschema(value):
    date = _parse(value)
    return value if date is None else _with_offset(date).isoformat(timespec="seconds")


def date_to_rfc822(value):
    date = _parse(value)
    return value if date is None else format_datetime(_with_offset(date))
