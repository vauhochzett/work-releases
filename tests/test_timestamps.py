"""Unit tests for dates.py"""

import datetime as dt

import pytest

from work.components.timestamps import (
    Timestamp,
    date_equals,
    shared_dates,
    single_shared_date,
)


def test_date_equals():
    """Regression tests for date_equals()"""

    # Same dt.date instance
    date_1 = dt.date(2000, 1, 1)
    date_2 = dt.date(2022, 2, 22)
    assert date_equals(date_1, date_1)
    assert date_equals(date_2, date_2)

    # Equal dt.date instance
    assert date_equals(dt.date(2020, 2, 2), dt.date(2020, 2, 2))

    # Modified copy (same date)
    assert date_equals(date_1, date_1.replace(year=2000))
    assert date_equals(date_2, date_2.replace(day=22))

    # Modified copy (shifted)
    assert not date_equals(date_1, date_1.replace(month=4))
    assert not date_equals(date_2, date_2.replace(year=2000, month=12, day=2))

    # Unequal dt.date instance
    assert not date_equals(dt.date(2020, 2, 2), dt.date(2020, 2, 3))
    assert not date_equals(dt.date(2010, 10, 10), dt.date(2001, 10, 10))

    # Same date dt.date and dt.datetime instances
    assert date_equals(dt.datetime(2020, 2, 20, 1, 1), dt.date(2020, 2, 20))
    assert date_equals(dt.date(1900, 12, 12), dt.datetime(1900, 12, 12, 1, 1))

    # Date of dt.datetime instance
    datetime_1 = dt.datetime(2022, 2, 22, 2, 22)
    assert date_equals(datetime_1, datetime_1.date())
    assert date_equals(datetime_1.date(), datetime_1)

    # Different date dt.date and dt.datetime instances
    assert not date_equals(dt.datetime(2020, 2, 20, 1, 1), dt.date(2020, 2, 1))
    assert not date_equals(dt.date(1900, 10, 4), dt.datetime(1900, 12, 12, 1, 1))

    # Same date dt.datetime instance, different time
    assert date_equals(dt.datetime(2020, 2, 20, 1, 1), dt.datetime(2020, 2, 20, 12, 12))
    assert date_equals(dt.datetime(2022, 1, 15, 15, 1), dt.datetime(2022, 1, 15, 14, 1))

    # Equal dt.datetime instance
    assert date_equals(datetime_1, datetime_1)

    # Edge cases: 0:00 time (should be equal to both its date and the previous)
    assert date_equals(dt.datetime(2023, 5, 22, 0, 0), dt.datetime(2023, 5, 22, 17, 55))
    assert date_equals(dt.datetime(2023, 5, 22, 0, 0), dt.datetime(2023, 5, 21, 20, 15))
    assert not date_equals(
        dt.datetime(2023, 5, 22, 0, 0), dt.datetime(2023, 5, 23, 1, 0)
    )
    assert not date_equals(
        dt.datetime(2023, 5, 22, 0, 0), dt.datetime(2023, 5, 20, 15, 0)
    )
    assert date_equals(dt.datetime(2025, 1, 1, 0, 0), dt.date(2025, 1, 1))
    assert date_equals(dt.datetime(2025, 1, 1, 0, 0), dt.date(2024, 12, 31))


def test_shared_dates():
    """Regression tests for shared_dates()"""

    # Happy case: one date shared
    left_happy = dt.datetime(2020, 2, 20, 12, 34)
    right_happy = dt.datetime(2020, 2, 20, 14, 56)
    assert shared_dates(left_happy.date(), left_happy.date()) == {left_happy.date()}
    assert shared_dates(left_happy, right_happy.date()) == {left_happy.date()}
    assert shared_dates(left_happy.date(), right_happy) == {left_happy.date()}
    assert shared_dates(left_happy, right_happy) == {left_happy.date()}
    assert shared_dates(right_happy, left_happy) == {left_happy.date()}

    # Happy case (negative): no date shared
    assert shared_dates(dt.date(2020, 1, 1), dt.date(2022, 12, 12)) == set()
    assert (
        shared_dates(dt.datetime(2023, 12, 15, 0, 1), dt.datetime(2023, 12, 14, 23, 59))
        == set()
    )

    # Edge case: both the same and at 0:00, so just one date expected
    left_zero_time = dt.datetime(2001, 1, 20, 0, 0)
    assert shared_dates(left_zero_time, left_zero_time) == {dt.date(2001, 1, 20)}

    # Edge case A: one with 0:00 time
    right_edge_a1 = dt.datetime(2001, 1, 19, 14, 41)
    right_edge_a2 = dt.datetime(2001, 1, 20, 20, 2)
    assert shared_dates(left_zero_time, right_edge_a1) == {right_edge_a1.date()}
    assert shared_dates(left_zero_time, right_edge_a2) == {right_edge_a2.date()}

    # Edge case B: both with 0:00 time
    right_zero_time_sm = dt.datetime(2001, 1, 19, 0, 0)
    right_zero_time_lg = dt.datetime(2001, 1, 21, 0, 0)
    assert shared_dates(left_zero_time, right_zero_time_sm) == {
        right_zero_time_sm.date()
    }
    assert shared_dates(left_zero_time, right_zero_time_lg) == {left_zero_time.date()}


def test_single_shared_date():
    """Regression tests for single_shared_date()"""

    # Happy cases: exactly one date shared
    left_happy = dt.datetime(2020, 2, 20, 12, 34)
    right_happy = dt.datetime(2020, 2, 20, 14, 56)
    # Just make sure the following don't fail with an exception
    single_shared_date(left_happy.date(), left_happy.date())
    single_shared_date(left_happy, right_happy.date())
    single_shared_date(left_happy.date(), right_happy)
    single_shared_date(left_happy, right_happy)
    single_shared_date(right_happy, left_happy)

    # Error case: no dates shared
    with pytest.raises(ValueError):
        single_shared_date(dt.date(2020, 1, 1), dt.date(2022, 12, 12))
    with pytest.raises(ValueError):
        single_shared_date(
            dt.datetime(2023, 12, 15, 0, 1), dt.datetime(2023, 12, 14, 23, 59)
        )

    # Error case: two dates shared
    with pytest.raises(ValueError):
        single_shared_date(left_happy, left_happy + dt.timedelta(days=1))


def test_Timestamp_ctor():
    """Regression tests for Timestamp()"""

    # Should not raise for any hour in [0, 29] and any minute in [0, 59]
    Timestamp(0, 0)
    Timestamp(23, 59)
    Timestamp(24, 0)
    Timestamp(29, 30)

    # Invalid values
    with pytest.raises(ValueError):
        Timestamp(-1, 0)
        Timestamp(0, 60)
        Timestamp(30, 0)
        Timestamp(50, 90)


def test_Timestamp_combined():
    """Regression tests for Timestamp().combined()"""

    baseline_datetime = dt.datetime(2025, 2, 20, 15, 30)
    assert Timestamp(15, 30).combined(baseline_datetime) == baseline_datetime
    assert Timestamp(24, 0).combined(baseline_datetime) == dt.datetime(
        2025, 2, 21, 0, 0
    )
    assert Timestamp(26, 30).combined(baseline_datetime) == dt.datetime(
        2025, 2, 21, 2, 30
    )
