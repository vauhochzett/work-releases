#!/usr/bin/env python3
"""Unit tests for dt_format.py"""

import datetime as dt

from work.components import dt_format


def test_readable_d():
    """Regression tests for date formats."""
    assert dt_format.readable_d(dt.date.today()) == "today"
    assert dt_format.readable_d(dt.date(2023, 12, 7)) == "on Thursday, 07.12.2023"


def test_readable_t():
    """Regression tests for time formats."""
    assert dt_format.readable_t(dt.datetime(1, 1, 1, 12, 30)) == "12:30"
    assert dt_format.readable_t(dt.datetime(1, 1, 1, 0, 0)) == "00:00"

    # Using the `base` parameter
    base = dt.datetime(2024, 5, 15, 23, 0)
    assert dt_format.readable_t(base, base.date()) == "23:00"
    assert dt_format.readable_t(base + dt.timedelta(hours=2), base.date()) == "25:00"
    assert dt_format.readable_t(dt.datetime(2024, 5, 16, 3, 0), base.date()) == "27:00"


def test_readable_dt():
    """Regression tests for datetime formats."""
    almost_now = dt.datetime.now().replace(hour=10, minute=12)
    assert dt_format.readable_dt(almost_now) == "10:12 today"
    other_time = dt.datetime(1955, 2, 20, 15, 3)
    assert dt_format.readable_dt(other_time) == "15:03 on Sunday, 20.02.1955"

    # Using the `base` parameter
    base, next_day = dt.date(2025, 3, 29), dt.datetime(2025, 3, 30, 0, 0)
    assert dt_format.readable_dt(next_day, base).startswith("24:00 on")
    this_night = dt.datetime.now().replace(hour=1, minute=0)
    yesterday: dt.date = this_night.date() - dt.timedelta(days=1)
    assert dt_format.readable_dt(this_night, base=yesterday) == "25:00 yesterday"


def test_strftime_relative():
    base = dt.date(2024, 5, 15)
    testee = dt_format.strftime_relative
    assert testee(dt.datetime(2024, 5, 15, 9, 5), "%H:%M", base) == "09:05"
    assert testee(dt.datetime(2024, 5, 16, 0, 0), "%H:%M", base) == "24:00"
    assert testee(dt.datetime(2024, 5, 16, 1, 30), "%H:%M", base) == "25:30"
    # The format is kept apart from the hour
    assert testee(dt.datetime(2024, 5, 16, 0, 0), "%H.%M h", base) == "24.00 h"


def test_date_fmt():
    """Ensure that the year is only printed for dates in other years."""
    date_this_year = dt.date.today().replace(day=24, month=10)
    assert date_this_year.strftime(dt_format.date_fmt(date_this_year)) == "24.10."
    date_other = dt.date(2009, 12, 3)
    assert date_other.strftime(dt_format.date_fmt(date_other)) == "03.12.2009"
