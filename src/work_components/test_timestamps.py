""" Unit tests for dates.py """

import datetime as dt

from work_components.timestamps import date_equals


def test_date_equals():
    """ Regression tests for date_equals() """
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
