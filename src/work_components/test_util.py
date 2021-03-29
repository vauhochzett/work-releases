#!/usr/bin/env python3
""" Unit tests for util.py """

import datetime as dt
import pytest
from typing import List, Tuple

from work_components import util


# fmt: off


def test_verify_date_arguments():
    """ Tests for util.verify_date_arguments() """
    for y, m, d in [
        (2020, None, None),
        (2000,   10, None),
        (1900,    1,    1),
    ]:
        # Should not raise
        util.verify_date_arguments(year=y, month=m, day=d)

    for u, v, w in [
        # Valid values, invalid combination
        (2000, None,   12),
        (None,    1,   25),
        (None,   10, None),
        (None, None,   10),
        # Invalid values, valid combination
        (  -2, None, None),
        (2000,  300, None),
        (10000,  12,    1),
        (1900,   10,   32),
        # Invalid both
        ( -50, None,    1),
        (None,   13, None),
    ]:
        with pytest.raises(ValueError):
            util.verify_date_arguments(year=u, month=v, day=w)

def test_minutes_difference():
    """ Tests for util.minutes_difference() """
    times_offsets: List[Tuple[dt.datetime, float]] = [
        (dt.datetime(2021,  3,  9, 23, 16),         23.5),
        (dt.datetime(2021, 12, 24, 18,  1),          4),
        (dt.datetime(2000,  2, 20, 14, 39, 12, 40), 12.32),
        (dt.datetime(2020, 10, 10, 10, 10),         10),
        (dt.datetime(2021,  3,  9, 23, 30),         14.52313),
        (dt.datetime(2019, 12, 31, 23, 55),       9999),
    ]

    for time, offset in times_offsets:
        left_time = time
        right_time = time + dt.timedelta(minutes=offset)
        expected_diff: float = offset
        actual_diff: float = util.minutes_difference(start=left_time, end=right_time)
        assert expected_diff == actual_diff


def test_get_period():
    """ Tests for util.get_period() """

    test_cases:List[Tuple[dt.date, dt.date, List[dt.date]]] = [
        (dt.date(2018, 5, 28), dt.date(2018, 6, 3),
            [dt.date(2018, m, d) for d, m in zip([28, 29, 30, 31, 1, 2, 3], [5] * 4 + [6] * 3)]),
        (dt.date(2001, 12, 30), dt.date(2002, 2, 1),
            [dt.date(2001, 12, 30), dt.date(2001, 12, 31)]
            + [dt.date(2002, 1, d) for d in range(1, 32)]
            + [dt.date(2002, 2, 1)]),
        # Corner case: Single day
        (dt.date(2100, 1, 31), dt.date(2100, 1, 31), [dt.date(2100, 1, 31)]),
        # Corner case: Negative period (should be equivalent)
        (dt.date(2099, 4, 30), dt.date(2099, 4, 26),
            [dt.date(2099, 4, d) for d in range(26, 31)]),
    ]

    for input_start, input_end, expected_result in test_cases:
        actual_result = util.get_period(period_start=input_start, period_end=input_end)
        assert expected_result == actual_result
