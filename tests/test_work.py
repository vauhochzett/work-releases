#!/usr/bin/env python3
"""Unit tests for work.py"""

# pylint: disable = protected-access, redefined-outer-name

import datetime as dt
import pathlib
import random
import unittest
from types import SimpleNamespace

import pytest  # pylint: disable-msg=import-error
from freezegun import freeze_time

from tests.test_helpers import datetimes_are_equal, get_datetime_HHMM
from work import InvalidOperationWarning, Work
from work.components import consts
from work.components.arguments import ADD_NAME, START_NAME, STOP_NAME, SWITCH_NAME
from work.components.container import Record
from work.components.dao.rc import RC
from work.components.dao.recess import Holiday, Vacation

START = START_NAME
STOP = STOP_NAME
SWITCH = SWITCH_NAME
ADD = ADD_NAME


@pytest.fixture
def tmp_work(tmp_path: pathlib.Path) -> Work:
    work = Work()
    work._connect(base_dir=tmp_path)
    work.debug = True
    return work


def test_get_single_time(tmp_work: Work):
    """Tests for the get_single_time argument unpacker.
    Parser is tested in `test_resolve_time_argument`."""

    RC.set_test_config(rounding_precision=15)

    expected_result_start = dt.datetime(2024, 9, 20, 14, 15)
    expected_result_stop = dt.datetime(2024, 9, 20, 14, 30)
    with freeze_time("2024-09-20 14:21:20"):
        actual_result_start = tmp_work.get_single_time(
            SimpleNamespace(time="now", mode=START)
        )
        actual_result_stop = tmp_work.get_single_time(
            SimpleNamespace(time="now", mode=STOP)
        )

    assert expected_result_start == actual_result_start
    assert expected_result_stop == actual_result_stop

    expected_result = get_datetime_HHMM("20:39")
    actual_result = tmp_work.get_single_time(SimpleNamespace(time="20:39", mode=START))
    assert datetimes_are_equal(expected_result, actual_result)


def test_get_time_from_and_to(tmp_work: Work):
    """Tests for the get_time_from_and_to argument unpacker.
    Parser is tested in `test_resolve_time_argument`."""

    # time_from, time_to, expected_result_from, expected_result_to
    # fmt: off
    test_cases: list[tuple[str, str, dt.datetime, dt.datetime]] = [
        ("1",     "2",     get_datetime_HHMM("01:00"), get_datetime_HHMM("02:00")),
        ("12:20", "5",     get_datetime_HHMM("12:20"), get_datetime_HHMM("05:00")),
        ("9:2",   "3:1",   get_datetime_HHMM("09:02"), get_datetime_HHMM("03:01")),
        ("21:12", "12:21", get_datetime_HHMM("21:12"), get_datetime_HHMM("12:21")),
        ("15",    "19:59", get_datetime_HHMM("15:00"), get_datetime_HHMM("19:59")),
        ("23:3",  "22:22", get_datetime_HHMM("23:03"), get_datetime_HHMM("22:22")),
    ]
    # fmt: on

    for time_f, time_t, expected_f, expected_t in test_cases:
        mode = random.choice([ADD, SWITCH])
        args = SimpleNamespace(time_from=time_f, time_to=time_t, mode=mode)
        actual_f, actual_t = tmp_work.get_time_from_and_to(
            args, baseline_date=dt.date.today()
        )

        assert datetimes_are_equal(expected_f, actual_f)
        assert datetimes_are_equal(expected_t, actual_t)


def dates_ns(*, since=None, period=None, month=None, week=None, day=None, date=None):
    return SimpleNamespace(
        since=since, period=period, month=month, week=week, day=day, date=date
    )


def test_get_selected_date(tmp_work: Work):
    """Tests for the get_selected_date argument unpacker.
    Parser is tested in `test_resolve_day_argument`."""

    # Two modes: No date given -> Today; Date given -> That date
    test_cases = [
        (None, dt.date.today()),
        ("12.1.19", dt.date(year=2019, month=1, day=12)),
    ]
    # --day
    for date_arg, expected_result in test_cases:
        actual_result = tmp_work.get_selected_date(dates_ns(day=date_arg))
        assert expected_result == actual_result


def test_get_selected_period(tmp_work: Work):
    """Tests for the get_selected_period argument unpacker"""

    # --since
    for arg in ["01.01.", dt.date.today().strftime("10.02.%y")]:
        since_result = tmp_work.get_selected_period(dates_ns(since=arg))
        period_result = tmp_work.get_selected_period(dates_ns(period=(arg, "today")))
        assert since_result == period_result

    # --period
    for args, exp_dates in [
        (("1.01.22", "02.1.2022"), [dt.date(2022, 1, 1), dt.date(2022, 1, 2)]),
        (("01.01.2022", "31.01.2022"), [dt.date(2022, 1, x) for x in range(1, 32)]),
        (("06.12.1999", "8.12.1999"), [dt.date(1999, 12, x) for x in range(6, 9)]),
    ]:
        assert exp_dates == tmp_work.get_selected_period(dates_ns(period=args))

    # --month / --week : tested by test_containing_X
    # --day   : tested by test_resolve_X_argument

    # No input = today
    assert [dt.date.today()] == tmp_work.get_selected_period(args=dates_ns())


## Tests for modes (start, stop, ...) ##


def test_start(tmp_work: Work):
    """Regression tests for _start()"""

    freeze_at: str = "2025-04-25 19:20:07"
    # Dry run
    start_time = dt.datetime(2025, 4, 25, 19, 18)
    tmp_work.dry_run = True
    with freeze_time(freeze_at):
        tmp_work._start(start_time)
    assert not tmp_work.dao.run_active()

    # Happy case
    tmp_work.dry_run = False
    with freeze_time(freeze_at):
        tmp_work._start(start_time)
    assert start_time == tmp_work.dao.get_start_time()

    # Starting with an active run
    with pytest.raises(InvalidOperationWarning, match="run is still active"):
        tmp_work._start(start_time)

    # With an active run, force overrides
    with freeze_time(freeze_at):
        tmp_work._start(start_time, force=True)


# TODO stop (see start)
def test_stop(tmp_work: Work):
    """Regression tests for _stop()"""

    # Can't stop with no active run
    with pytest.raises(InvalidOperationWarning, match="no run.*active"):
        tmp_work._stop(dt.datetime.now(), "", "")

    start_time = dt.datetime(2025, 4, 26, 19, 0)
    freeze_at: str = "2025-04-26 19:15:22"

    # Stopping with an identical start time cancels the run
    with freeze_time(freeze_at):
        tmp_work._start(start_time)
    assert tmp_work.dao.run_active()
    with pytest.raises(InvalidOperationWarning, match="run cancelled"):
        tmp_work._stop(start_time, "", "")
    assert not tmp_work.dao.run_active()

    stop_time = dt.datetime(2025, 4, 26, 22, 23)

    # Dry run
    with freeze_time(freeze_at):
        tmp_work._start(start_time)
    tmp_work.dry_run = True
    assert tmp_work.dao.run_active()
    tmp_work._stop(stop_time, "", "")
    assert tmp_work.dao.run_active()

    # Happy case
    tmp_work.dry_run = False
    minutes: float = 203
    actual_minutes: float = tmp_work._stop(stop_time, "cat", "msg")
    assert not tmp_work.dao.run_active()
    assert actual_minutes == minutes
    entries = tmp_work.dao.get_entries(start_time.date())
    assert len(entries) == 1
    assert entries[0].category == "cat"
    assert entries[0].message == "msg"
    assert entries[0].get_minutes() == minutes


# TODO yet to implement
@pytest.mark.xfail
def test_add(tmp_work: Work):
    """Regression tests for _add()"""
    raise NotImplementedError()


# TODO switch
def test_switch(tmp_work: Work):
    """Regression tests for _switch()"""

    with pytest.raises(InvalidOperationWarning, match="no run.*active"):
        tmp_work._switch(dt.datetime.now(), dt.datetime.now(), "", "", False)

    freeze_at: str = "2025-04-24 12:15:07"
    start_time = dt.datetime(2025, 4, 24, 12, 18)
    with freeze_time(freeze_at):
        tmp_work._start(start_time)

    # Switching at the start time = noop
    with pytest.raises(InvalidOperationWarning, match="identical to.*start time"):
        tmp_work._switch(start_time, start_time, "", "", False)
    assert start_time == tmp_work.dao.get_start_time()

    restart_time = dt.datetime(2025, 4, 24, 12, 58)
    with (
        freeze_time(freeze_at),
        pytest.raises(InvalidOperationWarning, match="[Dd]id nothing"),
    ):
        tmp_work._switch(start_time, restart_time, "", "", False)
    assert start_time == tmp_work.dao.get_start_time()

    after_restart = restart_time + dt.timedelta(minutes=1)
    with pytest.raises(InvalidOperationWarning, match="stop.*needs.*before.*restart"):
        tmp_work._switch(after_restart, restart_time, "", "", False)

    # Switching before the start
    before_start = start_time - dt.timedelta(minutes=1)
    with pytest.raises(InvalidOperationWarning, match="before the active.*start"):
        tmp_work._switch(before_start, before_start, "", "", False)

    # TODO The "happy cases" are just _start and _stop. Could be verified with a mock.


# TODO yet to implement
@pytest.mark.xfail
def test_ensure_valid_start_time(tmp_work: Work):
    """Regression tests for ensure_valid_start_time()"""
    raise NotImplementedError()


# TODO yet to implement
@pytest.mark.xfail
def test_cancel(tmp_work: Work):
    """Regression tests for _cancel()"""
    raise NotImplementedError()


# TODO yet to implement
@pytest.mark.xfail
def test_resume(tmp_work: Work):
    """Regression tests for _resume()"""
    raise NotImplementedError()


def test_export_tng(
    tmp_work: Work, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """End-to-end test of the TNG export, including selection and free days."""

    # Independent of the user's configuration
    expected_hours: dict[str, float] = dict(zip(consts.WEEKDAYS, [8.0] * 5 + [0.0] * 2))
    monkeypatch.setattr(
        tmp_work, "configuration", SimpleNamespace(expected_hours=expected_hours)
    )

    # Half-day holiday and half-day vacation on the same day, without entries
    tmp_work.recess_dao.add([Holiday(dt.date(2025, 12, 24), "0,5")])
    tmp_work.recess_dao.add([Vacation(dt.date(2025, 12, 24), "0,5")])

    # Full-day holiday without entries
    tmp_work.recess_dao.add([Holiday(dt.date(2025, 12, 25), "1")])

    # Regular day with an entry
    tmp_work.dao.add_protocol_entry(
        start_time=dt.datetime(2025, 12, 26, 10, 0),
        end_time=dt.datetime(2025, 12, 26, 12, 0),
        category="dev",
        message="fix",
    )

    args = dates_ns(period=("24.12.2025", "26.12.2025"))
    args.export_format = "tng"
    args.merge = None
    tmp_work.export(args)

    assert capsys.readouterr().out == (
        "* Mi. 24.12.\n08:00 - 12:00 urlaub \n\n* Fr. 26.12.\n10:00 - 12:00 dev fix\n"
    )


def test_can_i_add_this_stateless(tmp_work: Work):
    """Stateless checks for Work()._can_i_add_this(start, end)"""

    # a) Start date and end date within the same two days, or further apart

    # Ensure we are operating on the same day
    s1 = dt.datetime.now().replace(hour=12)
    e11 = s1 + dt.timedelta(minutes=30)
    # No error
    tmp_work._can_i_add_this(start_time=s1, end_time=e11, operation="TEST")

    e12 = s1 + dt.timedelta(days=2)
    with pytest.raises(InvalidOperationWarning):
        tmp_work._can_i_add_this(start_time=s1, end_time=e12, operation="TEST")

    # b) End time is before / after the start time

    s2 = dt.datetime.now().replace(hour=15, minute=15, second=0, microsecond=0)
    e21 = s2 + dt.timedelta(minutes=random.randint(1, 60), hours=random.randint(0, 2))
    # No error
    tmp_work._can_i_add_this(start_time=s2, end_time=e21, operation="TEST")

    e22 = s2 - dt.timedelta(minutes=random.randint(1, 60), hours=random.randint(0, 2))
    with pytest.raises(InvalidOperationWarning):
        tmp_work._can_i_add_this(start_time=s2, end_time=e22, operation="TEST")


def test_can_i_add_this_stateful(tmp_work: Work):
    """Stateful checks for Work()._can_i_add_this(start, end)"""

    # Has / does not have entry

    # Prepare
    s31 = tmp_work._dt_now_stripped().replace(hour=12, minute=15)
    e31 = s31 + dt.timedelta(hours=1)
    tmp_work.dao.add_protocol_entry(
        start_time=s31, end_time=e31, category="job", message="Some extra stuff"
    )

    # Possible, no overlap
    s32 = s31 + dt.timedelta(hours=2)
    e32 = e31 + dt.timedelta(hours=2)
    # No error
    tmp_work._can_i_add_this(start_time=s32, end_time=e32, operation="TEST")

    # Not possible, overlaps
    e33 = e31 + dt.timedelta(hours=5)
    with pytest.raises(InvalidOperationWarning):
        tmp_work._can_i_add_this(start_time=s31, end_time=e33, operation="TEST")


def test_filter_records():
    """Regression tests for Work.filter_records()"""

    def DT(*args, **kwargs):  # pylint: disable-msg=invalid-name
        return dt.datetime(*args, **kwargs)

    records: list[Record] = [
        Record(DT(2020, 3, 20, 12, 30), DT(2020, 3, 20, 14, 30), None, None),
        Record(DT(2020, 3, 20, 15, 30), DT(2020, 3, 20, 16, 30), "cat", None),
        Record(DT(2020, 3, 20, 16, 30), DT(2020, 3, 20, 17, 10), None, "msg"),
        Record(DT(2021, 4, 12, 10, 12), DT(2021, 4, 12, 11, 12), "cat", "msg"),
        Record(DT(2021, 4, 12, 12, 10), DT(2021, 4, 12, 13, 10), "CaT", "msG"),
        Record(DT(2021, 4, 12, 15, 59), DT(2021, 4, 12, 16, 59), "CAT", "MSG"),
        Record(DT(2022, 10, 1, 10, 11), DT(2022, 10, 1, 11, 10), None, "Msgeeee"),
        Record(DT(2022, 10, 1, 14, 22), DT(2022, 10, 1, 15, 33), "Category", None),
        Record(DT(2022, 10, 1, 16, 44), DT(2022, 10, 1, 17, 55), "Öther", "mÄsg"),
        Record(DT(2023, 7, 11, 17, 30), DT(2023, 7, 11, 18, 15), "cat", "egory"),
        Record(DT(2023, 7, 11, 18, 15), DT(2023, 7, 11, 18, 45), "other", "other"),
    ]

    # Case insensitive
    assert len(Work.filter_records(records, "cat", None)) == 5
    assert len(Work.filter_records(records, None, "msg")) == 4
    assert len(Work.filter_records(records, "cat", "msg")) == 3
    # Special case of umlauts
    assert len(Work.filter_records(records, "öther", "mäsg")) == 1

    # Case sensitive (smart case)
    assert len(Work.filter_records(records, "CaT", None)) == 1
    assert len(Work.filter_records(records, None, "MSG")) == 1
    assert len(Work.filter_records(records, "CaT", "msG")) == 1
    # Special case of umlauts
    assert len(Work.filter_records(records, "Öther", "mÄsg")) == 1

    # Glob patterns
    assert len(Work.filter_records(records, "Cat*", None)) == 1
    assert len(Work.filter_records(records, "[öoäaüu]the?", "m[ÄA]sg")) == 1
    assert len(Work.filter_records(records, "*t", "*g")) == 3


def test_date_buckets_invariant():
    """Regression tests for Work().DateBuckets() ctor"""
    # Should not raise
    Work.DateBuckets([dt.date(2019, 3, i) for i in range(5, 15)])
    Work.DateBuckets([dt.date(2024, 9, 1) + dt.timedelta(days=i) for i in range(200)])

    with pytest.raises(ValueError):
        Work.DateBuckets([dt.date(2021, 10, 12), dt.date(2022, 3, 1)])
    with pytest.raises(ValueError):
        Work.DateBuckets([dt.date(2021, 10, 12), dt.date(2021, 10, 14)])


def test_date_buckets_to_selector():
    """Regression tests for Work().DateBuckets().to_selector"""
    buckets_week = Work.DateBuckets([dt.date(2022, 2, i) for i in range(7, 14)])
    buckets_month = Work.DateBuckets([dt.date(2010, 10, i) for i in range(1, 32)])
    buckets_year = Work.DateBuckets(
        [dt.date(2025, 1, 1) + dt.timedelta(days=i) for i in range(365)]
    )
    sentinel = dt.date(9485, 12, 30)
    assert buckets_week.to_selector(sentinel) == "9485-12-30"
    assert buckets_month.to_selector(sentinel) == "53-9485"
    assert buckets_year.to_selector(sentinel) == "12/9485"


def test_date_buckets_to_selector_week():
    """Regression tests for Work().DateBuckets().to_selector; special case for weeks"""

    # Just need a bucket with [16, 7*16] days to force grouping by week.
    buckets_month = Work.DateBuckets([dt.date(2020, 12, i) for i in range(1, 32)])

    # Sometimes, the last week in a year is technically "week 1" of the following year.
    assert buckets_month.to_selector(dt.date(2019, 12, 30)) == "01-2020"
    assert buckets_month.to_selector(dt.date(2020, 1, 5)) == "01-2020"
    # In other cases, it is "week 53" of the previous.
    assert buckets_month.to_selector(dt.date(2020, 12, 31)) == "53-2020"
    assert buckets_month.to_selector(dt.date(2021, 1, 1)) == "53-2020"
    # Often, it is "week 52", though.
    assert buckets_month.to_selector(dt.date(2022, 12, 31)) == "52-2022"
    assert buckets_month.to_selector(dt.date(2023, 1, 1)) == "52-2022"


def test_date_buckets_date_format():
    """Regression tests for Work().DateBuckets().date_format"""
    buckets_single_year_current = Work.DateBuckets(
        [dt.date(dt.date.today().year, 2, i) for i in range(1, 20)]
    )
    buckets_single_year_other = Work.DateBuckets(
        [dt.date(2022, 2, i) for i in range(1, 20)]
    )
    buckets_multi_year_short = Work.DateBuckets(
        [dt.date(2021, 12, 31), dt.date(2022, 1, 1)]
    )
    buckets_multi_year_long = Work.DateBuckets(
        [dt.date(2023, 3, 1) + dt.timedelta(days=i) for i in range(600)]
    )
    assert buckets_single_year_current.date_format == "%d.%m."
    assert buckets_single_year_other.date_format == "%d.%m.%y"
    assert buckets_multi_year_short.date_format == "%d.%m.%y"
    assert buckets_multi_year_long.date_format == "%d.%m.%y"


def test_date_buckets_descriptor():
    """Regression tests for Work().DateBuckets().descriptor()"""
    buckets_days = Work.DateBuckets([dt.date(2019, 4, i) for i in range(1, 8)])
    buckets_weeks = Work.DateBuckets([dt.date(2021, 11, i) for i in range(1, 31)])
    buckets_months = Work.DateBuckets(
        [dt.date(1999, 1, 1) + dt.timedelta(days=i) for i in range(365)]
    )
    buckets_multi_year_days = Work.DateBuckets(
        [dt.date(1999, 12, 31), dt.date(2000, 1, 1)]
    )
    buckets_multi_year_weeks = Work.DateBuckets(
        [dt.date(2019, 12, 30) + dt.timedelta(days=i) for i in range(70)]
    )
    buckets_multi_year_months = Work.DateBuckets(
        [dt.date(2021, 12, 5) + dt.timedelta(days=i) for i in range(600)]
    )

    for expected, buckets in [
        (("Mon", "01.04.19"), buckets_days),
        (("w. 44", "01.11.21 – 07.11.21"), buckets_weeks),
        (("Jan", "01.01.99 – 31.01.99"), buckets_months),
        (("Fri", "31.12.99"), buckets_multi_year_days),
        (("w. 01", "30.12.19 – 05.01.20"), buckets_multi_year_weeks),
        (("Dec", "05.12.21 – 31.12.21"), buckets_multi_year_months),
    ]:
        assert expected == buckets.descriptor(buckets.to_selector(buckets._period[0]))


def test_get_index_selection(tmp_work: Work):
    """Regression tests for Work()._get_index_selection()"""

    test_case = unittest.TestCase()
    # Case 1: Enter nothing
    assert [] == tmp_work._get_index_selection("", 3)
    assert [] == tmp_work._get_index_selection("  ", 3)

    # Case 2 a: Enter single index
    assert [1] == tmp_work._get_index_selection("1", 2)
    assert [5] == tmp_work._get_index_selection("5", 6)
    assert [0] == tmp_work._get_index_selection("0", 100)

    # Case 2 b: Enter multiple indices, separated by space
    multiple_indices: list[tuple[list[int], int]] = [
        ([0, 1], 2),
        ([15, 0], 18),
        (list(range(100)), 100),
    ]
    for expected, count in multiple_indices:
        user_choice_list = [str(e) for e in expected]
        random.shuffle(user_choice_list)
        user_choice: str = " ".join(user_choice_list)
        actual: list[int] = tmp_work._get_index_selection(user_choice, count)
        test_case.assertCountEqual(expected, actual)

    # Case 3: Enter "all" for all or "last" for last
    for count in [1, 5, 16]:
        assert list(range(count)) == tmp_work._get_index_selection("all", count)
        assert [count - 1] == tmp_work._get_index_selection("last", count)

    # Error case 1: Enter invalid word(s)
    for invalid_word_s in ["some", "al l", "gimme", "all of them"]:
        with pytest.raises(IndexError):
            tmp_work._get_index_selection(invalid_word_s, 3)

    # Error case 2: Enter index/indices outside of the valid range
    for invalid_index_choice in ["-1", "5", "200", "0 1 2 3000", "0 -1"]:
        with pytest.raises(IndexError):
            tmp_work._get_index_selection(invalid_index_choice, 5)


def test_minutes_worked(tmp_work: Work):
    """Regression tests for Work()._minutes_worked()"""

    input_records: list[Record] = [
        Record(start=get_datetime_HHMM("10:00"), end=get_datetime_HHMM("12:00")),
        Record(start=get_datetime_HHMM("13:01"), end=get_datetime_HHMM("13:09")),
        Record(start=get_datetime_HHMM("23:58"), end=get_datetime_HHMM("23:59")),
    ]

    test_cases: list[tuple[list[Record], float]] = [
        ([], 0.0),
        (input_records[:1], 120.0),
        (input_records, 120 + 8 + 1.0),
    ]

    for given_records, expected_result in test_cases:
        actual_result = tmp_work._minutes_worked(records=given_records)
        assert expected_result == actual_result


def test_timedelta_str(tmp_work: Work):
    """Regression tests for Work()._timedelta_str(minutes)"""

    fmt_one = "{} {}".format
    fmt_h_m = "{} h {} m".format
    hour_inputs = [random.randint(1, 20) for i in range(20)]
    minute_inputs = [random.randint(1, 59) for i in range(20)]
    combined_inputs = [(m + (60 * h), h, m) for h, m in zip(hour_inputs, minute_inputs)]

    # input, expected_output
    # fmt: off
    test_cases = [
        # Cases to always check
        (0,     fmt_one(0, "m")),
        (0.4,   fmt_one(0, "m")),  # Rounds to 0
        (1,     fmt_one(1, "m")),
        (59,    fmt_one(59, "m")),
        (119,   fmt_h_m(1, 59)),
        (120,   fmt_one(2, "h")),
        (120.9, fmt_one(2, "h")),  # Rounds to 120
        (121,   fmt_h_m(2, 1)),
    ]
    # fmt: on

    for m in minute_inputs:
        test_cases.append((m, fmt_one(m, "m")))

    for h in hour_inputs:
        test_cases.append((h * 60, fmt_one(h, "h")))

    for inp, h, m in combined_inputs:
        test_cases.append((inp, fmt_h_m(h, m)))

    for minutes_input, expected_result in test_cases:
        actual_result = tmp_work._timedelta_str(minutes_input)
        assert actual_result == expected_result


def test_timedelta_str_signed(tmp_work: Work):
    """Regression tests for Work()._timedelta_str(minutes)"""

    MINUS = "-"
    PLUS = "+"
    # input, expected result's BEGINNING
    test_cases: list[tuple[float, tuple[str, str]]] = [
        (-12.9, ("12 m", MINUS)),
        (-0.9, ("0 m", MINUS)),
        (0.0, ("0 m", PLUS)),
        (19.0, ("19 m", PLUS)),
        (3.2, ("3 m", PLUS)),
    ]

    for input_val, expected_res in test_cases:
        actual_tds, actual_sig = tmp_work._timedelta_str_signed(minutes=input_val)
        expected_tds, expected_sig = expected_res
        assert expected_tds == actual_tds
        assert expected_sig == actual_sig


def test_dt_now_stripped(tmp_work: Work):
    """Regression tests for Work()._dt_now_stripped()"""

    result: dt.datetime = tmp_work._dt_now_stripped()
    now: dt.datetime = dt.datetime.now()
    assert result.second == 0
    assert result.microsecond == 0
    assert (result.hour, result.minute) == (now.hour, now.minute)
    assert result.date() == now.date()


def test_containing_week(tmp_work: Work):
    """Tests for Work()._containing_week()"""

    today: dt.date = dt.date.today()
    monday: dt.date = today - dt.timedelta(days=today.weekday())
    _, week_no, _ = today.isocalendar()

    test_cases: list[tuple[int, list[dt.date]]] = [
        (
            week_no,
            [monday + dt.timedelta(days=d) for d in range(7)],
        ),
    ]

    for input_week_no, expected_result in test_cases:
        actual_result = tmp_work._containing_week(week_no=input_week_no)
        assert expected_result == actual_result


def test_containing_month(tmp_work: Work):
    """Tests for Work()._containing_month()"""

    test_cases: list[tuple[dt.date, list[dt.date]]] = [
        (dt.date(2019, 2, 12), [dt.date(2019, 2, d) for d in range(1, 29)]),
        (dt.date(2019, 9, 30), [dt.date(2019, 9, d) for d in range(1, 31)]),
        (dt.date(2020, 2, 1), [dt.date(2020, 2, d) for d in range(1, 30)]),
        (dt.date(2022, 2, 20), [dt.date(2022, 2, d) for d in range(1, 29)]),
    ]

    for input_day, expected_result in test_cases:
        actual_result = tmp_work._containing_month(day=input_day)
        assert expected_result == actual_result
