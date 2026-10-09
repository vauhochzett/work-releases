#!/usr/bin/env python3
"""Date/time formatting"""

import datetime as dt

# Formats
TIME_FORMAT = "%H:%M"
DATE_FORMAT = "%d.%m.%Y"
DATE_FORMAT_FULL = "%A, " + DATE_FORMAT


def readable_d(date: dt.date) -> str:
    """Convert the given datetime.date to a human readable string with the day."""
    if date == dt.date.today():
        return "today"
    elif date == (dt.date.today() + dt.timedelta(days=1)):
        return "tomorrow"
    elif date == (dt.date.today() - dt.timedelta(days=1)):
        return "yesterday"
    else:
        return "on " + date.strftime(DATE_FORMAT_FULL)


def readable_t(time: dt.datetime, base: dt.date | None = None) -> str:
    """Convert the given datetime.datetime to a human-readable string.
    If `base` is given, format the hour relative to that date."""
    return strftime_relative(time, TIME_FORMAT, base or time.date())


def readable_dt(date_and_time: dt.datetime, base: dt.date | None = None) -> str:
    """Convert the given datetime.datetime to a human readable string with the time
    and day. If `base` is given, format the hour relative to that date."""
    base = base or date_and_time.date()
    result: str = readable_t(date_and_time, base)
    result += " " + readable_d(base)
    return result


def strftime_relative(time: dt.datetime, format_s: str, base: dt.date) -> str:
    """Format the given `time` relative to the `base` date. Handles "virtual hours"
    that extend into the following day, e.g. 24:00 or 25:30."""
    delta: int = (time.date() - base).days
    if delta != 0:
        hour_formatted = f"{time.hour + (24 * delta):0>2}"
        format_s = format_s.replace("%H", hour_formatted)
    return time.strftime(format_s)


def date_fmt(date_to_format: dt.date) -> str:
    """Return date format that only includes the year if it's not the current one."""
    if date_to_format.year == dt.date.today().year:
        return "%d.%m."
    return "%d.%m.%Y"
