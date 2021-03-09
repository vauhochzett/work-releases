#!/usr/bin/env python3
""" Unit tests for work.py """

import datetime as dt
import math
import random
import tempfile
from types import SimpleNamespace
from typing import List, Tuple

from work import InvalidOperationWarning, Work
from work_components.arguments import (
    ADD_NAME,
    START_NAME,
    STOP_NAME,
    SWITCH_NAMES,
)
from work_components.container import Record
from work_components.test_helpers import (
    get_datetime_HHMM,
    datetimes_are_equal,
)

TIME_FORMATTER = lambda t: t.strftime("%H:%M (%d.%m.%Y)")

START = START_NAME
STOP = STOP_NAME
SWITCH = SWITCH_NAMES[0]
ADD = ADD_NAME

_DIRS:List[tempfile.TemporaryDirectory] = []

def new_work() -> Work:
    TD = tempfile.TemporaryDirectory()
    _DIRS.append(TD)
    work = Work()
    work._reinit(base_dir=TD.name)
    return work

def teardown_module(module):
    for d in module._DIRS:
        d.cleanup()

WORK = new_work()


def test_get_single_time():
    """ Tests for the get_single_time argument unpacker.
    Parser is tested in `test_resolve_time_argument`. """

    expected_result = WORK._dt_now_stripped()
    actual_result_start = WORK.get_single_time(SimpleNamespace(time="now", mode=START))
    actual_result_stop = WORK.get_single_time(SimpleNamespace(time="now", mode=STOP))
    delta = lambda e, a: math.floor((e - a) / dt.timedelta(minutes=1))
    assert delta(expected_result, actual_result_start) in range(0, 15) # delta may be [0,  14]
    assert delta(expected_result, actual_result_stop) in range(-14, 1) # delta may be [-14, 0]

    expected_result = get_datetime_HHMM("20:39")
    actual_result = WORK.get_single_time(SimpleNamespace(time="20:39", mode=START))
    assert datetimes_are_equal(expected_result, actual_result)


def test_get_time_from_and_to():
    """ Tests for the get_time_from_and_to argument unpacker.
    Parser is tested in `test_resolve_time_argument`. """

    # time_from, time_to, expected_result_from, expected_result_to
    test_cases:List[Tuple[str, str, dt.datetime]] = [
        ("1",     "2",     get_datetime_HHMM("01:00"), get_datetime_HHMM("02:00")),
        ("12:20", "5",     get_datetime_HHMM("12:20"), get_datetime_HHMM("05:00")),
        ("9:2",   "3:1",   get_datetime_HHMM("09:02"), get_datetime_HHMM("03:01")),
        ("21:12", "12:21", get_datetime_HHMM("21:12"), get_datetime_HHMM("12:21")),
        ("15",    "19:59", get_datetime_HHMM("15:00"), get_datetime_HHMM("19:59")),
        ("23:3",  "22:22", get_datetime_HHMM("23:03"), get_datetime_HHMM("22:22")),
    ]

    for time_f, time_t, expected_f, expected_t in test_cases:
        mode = random.choice([ADD, SWITCH])
        args = SimpleNamespace(time_from=time_f, time_to=time_t, mode=mode)
        actual_f, actual_t = WORK.get_time_from_and_to(args, baseline_date=dt.date.today())

        assert datetimes_are_equal(expected_f, actual_f)
        assert datetimes_are_equal(expected_t, actual_t)


def test_get_date():
    """ Tests for the get_date argument unpacker.
    Parser is tested in `test_resolve_date_argument`. """

    # Two modes: No date given -> Today; Date given -> That date
    test_cases = [
        (None,      dt.date.today()),
        ("12.1.19", dt.date(year=2019, month=1, day=12)),
    ]
    for date_arg, expected_result in test_cases:
        actual_result = WORK.get_date(SimpleNamespace(date=date_arg))
        assert expected_result == actual_result


## TESTS FOR MODES
# TODO start (errors?) -> debug, dry_run arguments!
# TODO stop (see start)
# TODO add (see)
# TODO pause
# TODO cancel


def test_autopause_affects_slot():
    """ Tests for Work()._autopause_affects_slot(slot, autopause) """

    # Pause 1: 01.08.2019, 12:00–12:30
    autopause_1:Record = Record(dt.datetime(2019, 8, 1, 12, 0), dt.datetime(2019, 8, 1, 12, 30))

    slots_1_false:List[Record] = [
        # Completely not covered (before and after)
        Record(dt.datetime(2019, 8, 1, 10, 0), dt.datetime(2019, 8, 1, 11,  0)),
        Record(dt.datetime(2019, 8, 1, 14, 0), dt.datetime(2019, 8, 1, 14, 10)),

        # Touches pause (before and after)
        Record(dt.datetime(2019, 8, 1, 10,  0), dt.datetime(2019, 8, 1, 12, 0)),
        Record(dt.datetime(2019, 8, 1, 12, 30), dt.datetime(2019, 8, 1, 13, 0)),

        # Half-overlap (before and after)
        Record(dt.datetime(2019, 8, 1, 10,  0), dt.datetime(2019, 8, 1, 12, 15)),
        Record(dt.datetime(2019, 8, 1, 12, 15), dt.datetime(2019, 8, 1, 15,  0)),
    ]

    for given_slot_1_false in slots_1_false:
        result = WORK._autopause_affects_slot(slot=given_slot_1_false, autopause=autopause_1)
        assert result == False

    dt_today_at = lambda t: dt.datetime.combine(dt.date.today(), t)

    # Pause 2: Flexible date (current day), 10:00–14:00
    autopause_2:Record = Record(dt_today_at(dt.time(10, 0)), dt_today_at(dt.time(14, 0)))

    slots_2_false:List[Record] = [
        # One side overlap, the other side touched (before and after)
        Record(dt_today_at(dt.time( 9, 0)), dt_today_at(dt.time(14, 0))),
        Record(dt_today_at(dt.time(10, 0)), dt_today_at(dt.time(16, 0))),

        # Complete overlap, but definitely smaller than expected (5 minutes overlap)
        Record(dt_today_at(dt.time(9, 55)), dt_today_at(dt.time(14, 5))),
        Record(dt_today_at(dt.time(9,  0)), dt_today_at(dt.time(14, 5))),
        Record(dt_today_at(dt.time(9, 55)), dt_today_at(dt.time(15, 0))),

        # Complete overlap, but just about no overlap (< 15 minutes overlap)
        Record(dt_today_at(dt.time(9, 46)), dt_today_at(dt.time(14, 14))),
        Record(dt_today_at(dt.time(9,  0)), dt_today_at(dt.time(14, 14))),
        Record(dt_today_at(dt.time(9, 46)), dt_today_at(dt.time(15,  0))),
    ]

    for given_slot_2_false in slots_2_false:
        result = WORK._autopause_affects_slot(slot=given_slot_2_false, autopause=autopause_2)
        assert result == False

    slots_2_true:List[Record] = [
        # Just about valid (15 minutes overlap)
        Record(dt_today_at(dt.time(9, 45)), dt_today_at(dt.time(14, 15))),
        Record(dt_today_at(dt.time(9,  0)), dt_today_at(dt.time(14, 15))),
        Record(dt_today_at(dt.time(9, 45)), dt_today_at(dt.time(15,  0))),

        # Easily valid (15++ minutes overlap)
        Record(dt_today_at(dt.time(9, 0)), dt_today_at(dt.time(15,  0))),
        Record(dt_today_at(dt.time(0, 0)), dt_today_at(dt.time(15,  0))),
        Record(dt_today_at(dt.time(9, 0)), dt_today_at(dt.time(23, 59))),
        Record(dt_today_at(dt.time(0, 0)), dt_today_at(dt.time(23, 59))),
    ]

    for given_slot_2_true in slots_2_true:
        result = WORK._autopause_affects_slot(slot=given_slot_2_true, autopause=autopause_2)
        assert result == True


def test_can_i_add_this():
    """ Tests for Work()._can_i_add_this(start, end) """

    ## 1) Stateless checks

    # a) Dates the same / different

    # Ensure we are operating on the same day
    s1 = dt.datetime.now().replace(hour=12)
    e11 = s1 + dt.timedelta(minutes=30)
    # No error
    WORK._can_i_add_this(start_time=s1, end_time=e11, operation="TEST")

    e12 = s1 + dt.timedelta(days=1)
    # Expected error
    assert_throws_invop(lambda: WORK._can_i_add_this(start_time=s1, end_time=e12, operation="TEST"))

    # b) End time is before / after the start time

    s2 = dt.datetime.now().replace(hour=15, minute=15, second=0, microsecond=0)
    e21 = s2 + dt.timedelta(minutes=random.randint(1, 60), hours=random.randint(0, 2))
    # No error
    WORK._can_i_add_this(start_time=s2, end_time=e21, operation="TEST")

    e22 = s2 - dt.timedelta(minutes=random.randint(1, 60), hours=random.randint(0, 2))
    # Expected error
    assert_throws_invop(lambda: WORK._can_i_add_this(start_time=s2, end_time=e22, operation="TEST"))

    ## 2) Stateful checks

    # Has / does not have entry

    work = new_work()
    # Prepare
    s31 = work._dt_now_stripped().replace(hour=12, minute=15)
    e31 = s31 + dt.timedelta(hours=1)
    work.dao.add_protocol_entry(start_time=s31, end_time=e31, category="job", message="Some extra stuff")

    # Possible, no overlap
    s32 = s31 + dt.timedelta(hours=2)
    e32 = e31 + dt.timedelta(hours=2)
    # No error
    work._can_i_add_this(start_time=s32, end_time=e32, operation="TEST")

    # Not possible, overlaps
    e33 = e31 + dt.timedelta(hours=5)
    # Expected error
    assert_throws_invop(lambda: work._can_i_add_this(start_time=s31, end_time=e33, operation="TEST"))


def assert_throws_invop(action) -> None:
    try:
        action()
        # Not thrown
        assert False
    except InvalidOperationWarning:
        # Correctly thrown
        return


def test_minutes_worked():
    """ Regression tests for Work()._minutes_worked() """

    input_records:List[Record] = [
        Record(start=get_datetime_HHMM("10:00"), end=get_datetime_HHMM("12:00")),
        Record(start=get_datetime_HHMM("13:01"), end=get_datetime_HHMM("13:09")),
        Record(start=get_datetime_HHMM("23:58"), end=get_datetime_HHMM("23:59")),
    ]

    test_cases:List[Tuple[List[Record], float]] = [
        ([],                0.0),
        (input_records[:1], 120.0),
        (input_records,     120 + 8 + 1.0),
    ]

    for given_records, expected_result in test_cases:
        actual_result = WORK._minutes_worked(records=given_records)
        assert expected_result == actual_result


def test_total_pauses():
    """ Tests for Work()._total_pauses() """

    input_records:List[Record] = [
        Record(start=get_datetime_HHMM( "1:00"), end=get_datetime_HHMM( "9:00")),
        Record(start=get_datetime_HHMM("10:00"), end=get_datetime_HHMM("12:00")),
        Record(start=get_datetime_HHMM("12:00"), end=get_datetime_HHMM("13:00")),
        Record(start=get_datetime_HHMM("15:00"), end=get_datetime_HHMM("15:01")),
    ]

    test_cases:List[Tuple[List[Record], float]] = [
        ([],                 0.0),
        (input_records[0:1], 0.0),
        (input_records[1:3], 0.0),
        (input_records,      60 + 120.0),
    ]

    for given_records, expected_result in test_cases:
        actual_result = WORK._total_pauses(records=given_records)
        assert expected_result == actual_result


def test_timedelta_str():
    """ Regression tests for Work()._timedelta_str(minutes) """

    fmt_one = lambda h, s: "{} {}".format(h, s)
    fmt_h_m = lambda x, y: "{} h {} m".format(x, y)
    hour_inputs = [random.randint(1, 20) for i in range(20)]
    minute_inputs = [random.randint(1, 59) for i in range(20)]
    combined_inputs = [(m + (60 * h), h, m) for h, m in zip(hour_inputs, minute_inputs)]

    # input, expected_output
    test_cases = [
        # Cases to always check
        (0,     fmt_one(0, "m")),
        (0.4,   fmt_one(0, "m")), # Rounds to 0
        (1,     fmt_one(1, "m")),
        (59,    fmt_one(59, "m")),
        (119,   fmt_h_m(1, 59)),
        (120,   fmt_one(2, "h")),
        (120.9, fmt_one(2, "h")), # Rounds to 120
        (121,   fmt_h_m(2, 1)),
    ]

    for m in minute_inputs:
        test_cases.append((m, fmt_one(m, "m")))

    for h in hour_inputs:
        test_cases.append((h * 60, fmt_one(h, "h")))

    for inp, h, m in combined_inputs:
        test_cases.append((inp, fmt_h_m(h, m)))

    for minutes_input, expected_result in test_cases:
        actual_result = WORK._timedelta_str(minutes_input)
        assert actual_result == expected_result


def test_timedelta_str_signed():
    """ Regression tests for Work()._timedelta_str(minutes) """

    MINUS = "- "
    PLUS  = "+ "
    # input, expected result's BEGINNING
    test_cases:List[Tuple[float, str]] = [
        (-12.9, MINUS + "12"),
        ( -0.9, MINUS + "0"),
        (  0.0,  "0"),
        ( 19.0, PLUS + "19"),
        (  3.2, PLUS + "3"),
    ]

    for input_val, expected_begin in test_cases:
        result = WORK._timedelta_str_signed(minutes=input_val)
        actual_begin = result[:len(expected_begin)]
        assert expected_begin == actual_begin


def test_dt_now_stripped():
    """ Regression tests for Work()._dt_now_stripped() """

    result:dt.datetime = WORK._dt_now_stripped()
    now:dt.datetime = dt.datetime.now()
    assert result.second == 0
    assert result.microsecond == 0
    assert (result.hour, result.minute) == (now.hour, now.minute)
    assert result.date() == now.date()


def test_containing_week():
    """ Tests for Work()._containing_week() """

    test_cases:List[Tuple[dt.date, List[dt.date]]] = [
        (dt.date(2019, 3, 13), [dt.date(2019, 3, d) for d in [11, 12, 13, 14, 15, 16, 17]]),
        (dt.date(2019, 5, 31), [dt.date(2019, 5, d) for d in [27, 28, 29, 30, 31]] + [dt.date(2019, 6, 1), dt.date(2019, 6, 2)]),
        (dt.date(2019, 12, 1), [dt.date(2019, 11, d) for d in [25, 26, 27, 28, 29, 30]] + [dt.date(2019, 12, 1)]),
    ]

    for input_day, expected_result in test_cases:
        actual_result = WORK._containing_week(day=input_day)
        assert expected_result == actual_result


def test_containing_month():
    """ Tests for Work()._containing_month() """

    test_cases:List[Tuple[dt.date, List[dt.date]]] = [
        (dt.date(2019, 2, 12), [dt.date(2019, 2, d) for d in range(1, 29)]),
        (dt.date(2019, 9, 30), [dt.date(2019, 9, d) for d in range(1, 31)]),
        (dt.date(2020, 2,  1), [dt.date(2020, 2, d) for d in range(1, 30)]),
    ]

    for input_day, expected_result in test_cases:
        actual_result = WORK._containing_month(day=input_day)
        assert expected_result == actual_result
