#!/usr/bin/env python3
""" Unit tests for dt_parse.py """

import datetime as dt
import math
from typing import List, Tuple

import pytest  # pylint: disable-msg=import-error

import work_components.dt_parse as dtp
from work_components.tests.test_helpers import (
    datetimes_are_equal,
    get_date_DD,
    get_date_DDMM,
    get_date_DDMMYYYY,
    get_datetime_HHMM,
    get_time_HHMM,
    times_are_equal,
)

LONG_TIME_FORMAT = "%H:%M %d.%m.%Y"


def test_resolve_time_argument():
    """Tests for the time argument parser.
    Special case: "now"."""

    today = dt.date.today()
    expected_result = dt.datetime.now().replace(second=0, microsecond=0)
    actual_results_down = [
        dtp.resolve_time_argument(argument=arg, baseline_date=today, rounding_mode=rou)
        for arg, rou in [
            ("now", dtp.RoundingMode.DOWN),
            ("now-", dtp.RoundingMode.UP),
            ("now-", dtp.RoundingMode.DOWN),
            ("now-", dtp.RoundingMode.NONE),
        ]
    ]

    actual_results_up = [
        dtp.resolve_time_argument(argument=arg, baseline_date=today, rounding_mode=rou)
        for arg, rou in [
            ("now", dtp.RoundingMode.UP),
            ("now+", dtp.RoundingMode.UP),
            ("now+", dtp.RoundingMode.DOWN),
            ("now+", dtp.RoundingMode.NONE),
        ]
    ]

    actual_results_none = [
        dtp.resolve_time_argument(argument=arg, baseline_date=today, rounding_mode=rou)
        for arg, rou in [
            ("now", dtp.RoundingMode.NONE),
            ("now!", dtp.RoundingMode.UP),
            ("now!", dtp.RoundingMode.DOWN),
            ("now!", dtp.RoundingMode.NONE),
        ]
    ]

    def delta(expected, actual):
        return math.floor((expected - actual) / dt.timedelta(minutes=1))

    # delta may be [0,  14]
    for actual_result_down in actual_results_down:
        assert delta(expected_result, actual_result_down) in range(0, 15)
    # delta may be [-14, 0]
    for actual_result_up in actual_results_up:
        assert delta(expected_result, actual_result_up) in range(-14, 1)
    # no delta allowed
    for actual_result_none in actual_results_none:
        assert delta(expected_result, actual_result_none) == 0

    # Regression test: Ensure the rounding mode does *not* influence exact time parsing
    expected_result = get_datetime_HHMM("23:59")
    for rounding_mode in [
        dtp.RoundingMode.UP,
        dtp.RoundingMode.DOWN,
        dtp.RoundingMode.NONE,
    ]:
        actual_result = dtp.resolve_time_argument(
            argument="23:59", baseline_date=dt.date.today(), rounding_mode=rounding_mode
        )
        assert datetimes_are_equal(expected_result, actual_result)


def test_round_time_basic():
    """Tests for dt_parse.round_time(baseline_time, mode)"""

    time_norounding_1 = get_datetime_HHMM("9:15")
    time_norounding_2 = get_datetime_HHMM("15:00")
    time_norounding_3 = get_datetime_HHMM("23:30")

    # mode, baseline_time, expected_result
    # fmt: off
    test_cases = [
        # No rounding necessary
        (dtp.RoundingMode.DOWN, time_norounding_1, time_norounding_1),
        (dtp.RoundingMode.UP,   time_norounding_1, time_norounding_1),
        (dtp.RoundingMode.DOWN, time_norounding_2, time_norounding_2),
        (dtp.RoundingMode.UP,   time_norounding_3, time_norounding_3),

        # Rounding down (normal)
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("09:14"), get_datetime_HHMM("09:00")),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("20:40"), get_datetime_HHMM("20:30")),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("12:25"), get_datetime_HHMM("12:15")),

        # Rounding down (edge: hour boundary)
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("08:01"), get_datetime_HHMM("08:00")),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("21:59"), get_datetime_HHMM("21:45")),

        # Rounding up (normal)
        (dtp.RoundingMode.UP, get_datetime_HHMM("13:20"), get_datetime_HHMM("13:30")),
        (dtp.RoundingMode.UP, get_datetime_HHMM("19:33"), get_datetime_HHMM("19:45")),
        (dtp.RoundingMode.UP, get_datetime_HHMM("23:12"), get_datetime_HHMM("23:15")),

        # Rounding up (edge: hour boundary)
        (dtp.RoundingMode.UP, get_datetime_HHMM("05:01"), get_datetime_HHMM("05:15")),
        (dtp.RoundingMode.UP, get_datetime_HHMM("02:59"), get_datetime_HHMM("03:00")),
        (dtp.RoundingMode.UP, get_datetime_HHMM("18:57"), get_datetime_HHMM("19:00")),

        # Sanity check days and years being handled (normal case, edge case)
        (
            dtp.RoundingMode.DOWN,
            dt.datetime.strptime("00:01 12.02.1999", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 12.02.1999", LONG_TIME_FORMAT),
        ),
        (
            dtp.RoundingMode.DOWN,
            dt.datetime.strptime("23:59 01.01.2000", LONG_TIME_FORMAT),
            dt.datetime.strptime("23:45 01.01.2000", LONG_TIME_FORMAT),
        ),
        (
            dtp.RoundingMode.UP,
            dt.datetime.strptime("00:14 01.01.2001", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:15 01.01.2001", LONG_TIME_FORMAT),
        ),
        (
            dtp.RoundingMode.UP,
            dt.datetime.strptime("23:55 31.12.2018", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 01.01.2019", LONG_TIME_FORMAT),
        ),
        (
            dtp.RoundingMode.UP,
            dt.datetime.strptime("23:52 01.01.2000", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 02.01.2000", LONG_TIME_FORMAT),
        ),
    ]
    # fmt: on

    for mode, baseline_time, expected_result in test_cases:
        actual_result = dtp.round_time(baseline_time, mode)
        assert datetimes_are_equal(expected_result, actual_result)


def test_round_time_buckets():
    """Tests for dt_parse.round_time(baseline_time, mode) varying the buckets"""

    # A few test cases with different buckets
    # fmt: off
    test_cases = [
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("02:59"), 5, get_datetime_HHMM("02:55"),),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("02:59"), 15, get_datetime_HHMM("02:45"),),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("02:59"), 30, get_datetime_HHMM("02:30"),),
        (dtp.RoundingMode.DOWN, get_datetime_HHMM("02:59"), 60, get_datetime_HHMM("02:00"),),
        (dtp.RoundingMode.UP, get_datetime_HHMM("20:03"), 1, get_datetime_HHMM("20:03"),),
        (dtp.RoundingMode.UP, get_datetime_HHMM("20:03"), 20, get_datetime_HHMM("20:20"),),
        (dtp.RoundingMode.UP, get_datetime_HHMM("20:03"), 40, get_datetime_HHMM("20:40"),),
    ]
    # fmt: on

    for mode, baseline_time, buckets, expected_result in test_cases:
        actual_result = dtp.round_time(baseline_time, mode, buckets=buckets)
        assert datetimes_are_equal(expected_result, actual_result)


def test_parse_time_str():
    """Tests for dt_parse.parse_time_str(time_str)"""

    # given_str, expected_result
    # fmt: off
    test_cases: List[Tuple[str, dt.time]] = [
        # Just the hour
        ( "0", get_time_HHMM("00:00")),
        ( "1", get_time_HHMM("01:00")),
        ("12", get_time_HHMM("12:00")),
        ("19", get_time_HHMM("19:00")),
        ("23", get_time_HHMM("23:00")),
        # HH:MM
        ("00:00", get_time_HHMM("00:00")),
        ("05:2",  get_time_HHMM("05:02")),
        ( "7:29", get_time_HHMM("07:29")),
        ("22:01", get_time_HHMM("22:01")),
        ("23:59", get_time_HHMM("23:59")),
    ]
    # fmt: on

    for given_str, expected_result in test_cases:
        actual_result: dt.time = dtp.parse_time_str(given_str)
        assert times_are_equal(expected_result, actual_result)


def test_parse_time_period_str():
    """Tests for dt_parse.parse_time_period_str(period_str)"""

    # given_str, expected_result
    # fmt: off
    test_cases: List[Tuple[str, Tuple[int, int]]] = [
        # Just the hour
        ( "0", ( 0, 0)),
        ( "1", ( 1, 0)),
        ("12", (12, 0)),
        ("19", (19, 0)),
        ("23", (23, 0)),
        # HH:MM
        ("00:00", ( 0,  0)),
        ("05:2",  ( 5,  2)),
        ( "7:29", ( 7, 29)),
        ("22:01", ( 22, 1)),
        ("23:59", (23, 59)),
    ]
    # fmt: on

    for given_str, expected_result in test_cases:
        actual_result: Tuple[int, int] = dtp.parse_time_period_str(given_str)
        assert actual_result == expected_result


def test_resolve_day_argument():
    """Tests for the day argument parser."""

    argument_unique_prefix: List[str] = [
        "yesterday",
        "monday",
        "wednesday",
        "friday",
    ]

    argument_shared_prefix: List[str] = [
        "today",
        "tuesday",
        "thursday",
        "saturday",
        "sunday",
    ]

    for min_prefix_len, day_names in [
        (1, argument_unique_prefix),  # 1 letter is enough for unique prefix
        (2, argument_shared_prefix),  # share first letter with 1 other day
    ]:
        for day_name in day_names:
            results: List[dt.date] = []
            for end_idx in range(min_prefix_len, len(day_name)):
                prefix: str = day_name[0:end_idx]
                # Should *not* raise
                results.append(dtp.resolve_day_argument(argument=prefix))
            # Should all be the same date, independent of prefix length
            assert len(set(results)) == 1

    for non_match in ["", "day", "ues", "s", "t"]:
        with pytest.raises(ValueError):
            dtp.resolve_day_argument(argument=non_match)

    # Ensure that regular date parsing still goes through
    assert dtp.resolve_day_argument("1.2.29") == dt.date(year=2029, month=2, day=1)

    # Today's day name should result in last week's equivalent day.
    todays_name: str = dt.date.today().strftime("%A")
    assert dtp.resolve_day_argument(todays_name) != dtp.resolve_day_argument("today")


def test_parse_date_str():
    """Tests for dt_parse.parse_date_str(date_str)"""

    # given_str, expected_result
    # fmt: off
    test_cases = [
        # No year or month given
        ("01.", get_date_DD("01.")),
        ( "2.", get_date_DD("02.")),
        ("19.", get_date_DD("19.")),
        ("25.", get_date_DD("25.")),
        # No year given
        ("01.01.", get_date_DDMM("01.01.")),
        ("12.2.",  get_date_DDMM("12.02.")),
        ("29.03.", get_date_DDMM("29.03.")),
        ( "9.9.",  get_date_DDMM("09.09.")),
        ("24.12.", get_date_DDMM("24.12.")),
        # Explicit year given (%y)
        ("01.01.19", get_date_DDMMYYYY("01.01.2019")),
        (  "2.2.20", get_date_DDMMYYYY("02.02.2020")),
        ( "25.3.21", get_date_DDMMYYYY("25.03.2021")),
        (  "4.4.01", get_date_DDMMYYYY("04.04.2001")),
        ( "9.09.19", get_date_DDMMYYYY("09.09.2019")),
    ]
    # fmt: on

    for given_str, expected_result in test_cases:
        actual_result: dt.date = dtp.parse_date_str(given_str)
        assert expected_result == actual_result
