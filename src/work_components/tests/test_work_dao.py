#!/usr/bin/env python3
""" Unit tests for work_dao """

import datetime as dt
from typing import Callable, List

import pytest  # pylint: disable-msg=import-error

from work_components.container import Record
from work_components.dao.core import WorkDao
from work_components.tests.test_helpers import (  # pylint: disable-msg=unused-import
    fixture_tmp_work_dao,
    get_datetime_HHMM,
)


def test_start_stop_cancel(tmp_work_dao: WorkDao):
    """Basic functionality of start_run(), stop_run(), cancel_run()"""

    # start and stop only work on the current date
    base_date: dt.date = dt.date.today()

    # Inactive: Can't stop
    with pytest.raises(RuntimeError):
        tmp_work_dao.stop_run(dt.datetime(2000, 1, 1), "", "")

    # Still inactive, so we can start
    tmp_work_dao.start_run(start_time=dt.datetime.combine(base_date, dt.time(11, 0)))

    # Cancel run, then we can start again
    tmp_work_dao.cancel_run()
    tmp_work_dao.start_run(start_time=dt.datetime.combine(base_date, dt.time(11, 0)))

    # Already active, so we can't start again
    with pytest.raises(IOError):
        tmp_work_dao.start_run(dt.datetime(2000, 1, 1))

    # Final start time
    start_time: dt.datetime = dt.datetime.combine(base_date, dt.time(12, 0))

    # Force start works, though
    tmp_work_dao.start_run(start_time, force=True)
    tmp_work_dao.start_run(dt.datetime.combine(base_date, dt.time(2, 0)), force=True)
    tmp_work_dao.start_run(start_time, force=True)

    # Active, so we can stop
    end_time: dt.datetime = dt.datetime.combine(base_date, dt.time(12, 30))
    category: str = "extra/work"
    message: str = "Did some extra work today!"
    tmp_work_dao.stop_run(
        end_time=end_time,
        category=category,
        message=message,
    )

    # Expected outcome: We have an entry from 12:00 to 12:30
    actual_entries: List[Record] = tmp_work_dao.get_entries(date=base_date)
    expected_entries: List[Record] = [
        Record(start=start_time, end=end_time, category=category, message=message)
    ]

    assert actual_entries == expected_entries


def test_add_protocol_entry_raisers(tmp_work_dao: WorkDao):
    """Regression tests for error handling in add_protocol_entry()"""

    # End time needs to be after start time
    with pytest.raises(ValueError):
        tmp_work_dao.add_protocol_entry(
            start_time=dt.datetime(2000, 1, 1, 13, 0),
            end_time=dt.datetime(2000, 1, 1, 12, 0),
            category="",
            message="",
        )

    # Start and end time need to lie on the same date
    with pytest.raises(ValueError):
        tmp_work_dao.add_protocol_entry(
            start_time=dt.datetime(2000, 1, 1, 12, 0),
            end_time=dt.datetime(2000, 1, 2, 23, 0),
            category="",
            message="",
        )

    expected_entry: Record = Record(
        start=dt.datetime(2010, 11, 12, 12, 10),
        end=dt.datetime(2010, 11, 12, 12, 50),
        category="",
        message="",
    )

    # Any date is possible
    tmp_work_dao.add_protocol_entry(
        start_time=expected_entry.start,
        end_time=expected_entry.end,
        category=expected_entry.category,
        message=expected_entry.message,
    )

    # Times may not overlap with an existing entry
    with pytest.raises(RuntimeError):
        # Intentionally use the same category and message, to check if hidden merging happens
        tmp_work_dao.add_protocol_entry(
            start_time=dt.datetime(2010, 11, 12, 12, 30),
            end_time=dt.datetime(2010, 11, 12, 13, 30),
            category=expected_entry.category,
            message=expected_entry.message,
        )

    # No entry except for the one
    assert [expected_entry] == tmp_work_dao.get_entries(
        date=expected_entry.start.date()
    )

    # Force in overlapping entry (may not raise)
    tmp_work_dao.add_protocol_entry(
        start_time=dt.datetime(2010, 11, 12, 12, 30),
        end_time=dt.datetime(2010, 11, 12, 13, 30),
        category="other/category",
        message="a message",
        force=True,  # forced
    )

    # No further checks (covered in other test case)
    assert 2 == len(tmp_work_dao.get_entries(date=expected_entry.start.date()))


def test_add_protocol_entry(tmp_work_dao: WorkDao):
    """Regression tests for the functionality of add_protocol_entry()"""

    add_record: Callable[
        [Record, bool], None
    ] = lambda r, f: tmp_work_dao.add_protocol_entry(
        start_time=r.start,
        end_time=r.end,
        category=r.category,
        message=r.message,
        force=f,
    )

    # 1: Classic merging and sorting
    input_entries_happy: List[Record] = [
        Record(start=get_datetime_HHMM("12:00"), end=get_datetime_HHMM("13:00")),
        Record(start=get_datetime_HHMM("13:00"), end=get_datetime_HHMM("15:00")),
        Record(
            start=get_datetime_HHMM("16:00"),
            end=get_datetime_HHMM("17:00"),
            category="some/cat",
        ),
        Record(
            start=get_datetime_HHMM("17:00"),
            end=get_datetime_HHMM("17:02"),
            category="some/cat",
        ),
        Record(
            start=get_datetime_HHMM("15:12"),
            end=get_datetime_HHMM("15:59"),
            category="what is happening here?",
            message="something/weird",
        ),
    ]

    expected_entries_happy: List[Record] = [
        Record(start=get_datetime_HHMM("12:00"), end=get_datetime_HHMM("15:00")),
        Record(
            start=get_datetime_HHMM("15:12"),
            end=get_datetime_HHMM("15:59"),
            category="what is happening here?",
            message="something/weird",
        ),
        Record(
            start=get_datetime_HHMM("16:00"),
            end=get_datetime_HHMM("17:02"),
            category="some/cat",
        ),
    ]

    for entry in input_entries_happy:
        add_record(entry, False)

    # Ensures order and contents are equal
    assert expected_entries_happy == tmp_work_dao.get_entries()

    # 2: Forcing / overwriting / cutting

    force_over_all: Record = Record(
        start=get_datetime_HHMM("12:00"),
        end=get_datetime_HHMM("18:00"),
        category="forced_over",
        message="entry",
    )

    add_record(force_over_all, True)

    # Only one remaining (all overwritten)
    assert [force_over_all] == tmp_work_dao.get_entries()

    split: Record = Record(
        start=get_datetime_HHMM("14:33"),
        end=get_datetime_HHMM("14:44"),
        category="splitter",
        message="cut you up",
    )

    add_record(split, True)

    # Split up in the middle
    assert [
        Record(
            start=force_over_all.start,
            end=split.start,
            category=force_over_all.category,
            message=force_over_all.message,
        ),
        split,
        Record(
            start=split.end,
            end=force_over_all.end,
            category=force_over_all.category,
            message=force_over_all.message,
        ),
    ] == tmp_work_dao.get_entries()

    cut_in_from_right: Record = Record(
        start=get_datetime_HHMM("17:57"),
        end=get_datetime_HHMM("18:08"),
        category="cutter",
        message="from the right!",
    )

    cut_in_from_left: Record = Record(
        start=get_datetime_HHMM("11:01"),
        end=get_datetime_HHMM("12:02"),
        category="cutter",
        message="from the left!",
    )

    for entry in [cut_in_from_right, cut_in_from_left]:
        add_record(entry, True)

    # Cut from left and right
    assert [
        cut_in_from_left,
        Record(
            start=cut_in_from_left.end,
            end=split.start,
            category=force_over_all.category,
            message=force_over_all.message,
        ),
        split,
        Record(
            start=split.end,
            end=cut_in_from_right.start,
            category=force_over_all.category,
            message=force_over_all.message,
        ),
        cut_in_from_right,
    ] == tmp_work_dao.get_entries()

    cut_subsume_and_merge: Record = Record(
        start=get_datetime_HHMM("12:02"),
        end=get_datetime_HHMM("17:30"),
        category="cutter",
        message="from the left!",
    )

    add_record(cut_subsume_and_merge, True)

    # Cut, subsume, merge
    assert [
        # cut_in_from_left is merged
        # anonymous cut up record #1 is subsumed
        # split is subsumed
        Record(
            start=cut_in_from_left.start,
            end=cut_subsume_and_merge.end,
            category=cut_subsume_and_merge.category,
            message=cut_subsume_and_merge.message,
        ),
        # anonymous cut up record #2 is cut again :)
        Record(
            start=cut_subsume_and_merge.end,
            end=cut_in_from_right.start,
            category=force_over_all.category,
            message=force_over_all.message,
        ),
        cut_in_from_right,
    ] == tmp_work_dao.get_entries()


def test_get_start_time(tmp_work_dao: WorkDao):
    """Tests for get_start_time() and run_active()"""

    # No run active, so we expect False / None
    assert tmp_work_dao.run_active() == False
    assert tmp_work_dao.get_start_time() is None

    start_time: dt.datetime = dt.datetime.now().replace(second=0, microsecond=0)
    tmp_work_dao.start_run(start_time=start_time)

    # Active run, so we expect True / <start_time>
    assert tmp_work_dao.run_active() == True
    assert tmp_work_dao.get_start_time() == start_time


def test_get_entries_has_entry(tmp_work_dao: WorkDao):
    """Tests for get_entries(), has_entry(), protocol_empty()"""

    # No entries yet...
    # ...so this should be True
    assert True == tmp_work_dao.protocol_empty()

    # ...so these should all be False
    assert False == tmp_work_dao.has_entry(start_time=dt.datetime(2020, 12, 12, 10, 0))
    assert False == tmp_work_dao.has_entry(
        start_time=dt.datetime.now(),
        end_time=dt.datetime.now() + dt.timedelta(minutes=60),
    )

    # ...so this should return an empty list
    assert [] == tmp_work_dao.get_entries()
    assert [] == tmp_work_dao.get_entries(date=dt.date(year=2020, month=12, day=24))

    # Entries to find
    entries_to_find_2020: List[Record] = [
        # fmt: off
        # Two entries on the same date
        Record(dt.datetime(2020, 12, 12, 12,  0), dt.datetime(2020, 12, 12, 12, 12), "", ""),
        Record(dt.datetime(2020, 12, 12, 12, 30), dt.datetime(2020, 12, 12, 12, 59), "", ""),
        # One on another date of the same month
        Record(dt.datetime(2020, 12, 24, 18, 25), dt.datetime(2020, 12, 24, 22, 34), "", ""),
        # One on another date of the same year, but a different month
        Record(dt.datetime(2020,  2, 28,  1, 10), dt.datetime(2020,  2, 28, 21, 12), "", ""),
        # fmt: on
    ]
    # One in another year
    entry_to_find_2010: Record = Record(
        dt.datetime(2010, 1, 1, 10, 0), dt.datetime(2010, 1, 1, 12, 0), "", ""
    )
    # One totally different entry, with category and message set
    entry_to_find_2025: Record = Record(
        start=dt.datetime(2025, 4, 19, 22, 10),
        end=dt.datetime(2025, 4, 19, 23, 32),
        category="some-extra-work",
        message="This is free-text, right?",
    )
    # Add some entries that we can expect to find later
    for record in [
        *entries_to_find_2020,
        entry_to_find_2010,
        entry_to_find_2025,
    ]:
        tmp_work_dao.add_protocol_entry(
            start_time=record.start,
            end_time=record.end,
            category=record.category,
            message=record.message,
        )

    # fmt: off

    # Now these should match something
    for x, y in [
        # Within an existing entry
        (dt.datetime(2020, 12, 12, 12,  5), None),
        # Leak into from eather side (left, then right)
        (dt.datetime(2020, 12, 12, 10,  0), dt.datetime(2020, 12, 12, 12, 31)),
        (dt.datetime(2020, 12, 12, 12, 58), dt.datetime(2020, 12, 12, 13,  1)),
        # Subsumed by an existing entry
        (dt.datetime(2010,  1,  1, 11,  0), dt.datetime(2010,  1,  1, 11, 30)),
        # Subsumes an existing entry
        (dt.datetime(2010,  1,  1,  1,  0), dt.datetime(2010,  1,  1, 22,  0)),
    ]:
        assert True == tmp_work_dao.has_entry(start_time=x, end_time=y)

    # Touching on both sides is allowed, though
    for v, w in [
        # Touch from the left
        (dt.datetime(2020, 12, 12, 10,  0), dt.datetime(2020, 12, 12, 12,  0)),
        # Touch from the right
        (dt.datetime(2020, 12, 12, 12, 12), None),
        (dt.datetime(2020, 12, 12, 12, 12), dt.datetime(2020, 12, 12, 12, 13)),
    ]:
        assert False == tmp_work_dao.has_entry(start_time=v, end_time=w)

    # protocol_empty()
    assert False == tmp_work_dao.protocol_empty()

    # get_entries()
    # Specify all fields to find a specific day
    assert [entry_to_find_2010] == tmp_work_dao.get_entries(date=entry_to_find_2010.start.date())
    assert [entry_to_find_2025] == tmp_work_dao.get_entries(date=entry_to_find_2025.start.date())

    # Specify year, month, day to find exact date
    assert 2 == len(tmp_work_dao.get_entries(date=dt.date(year=2020, month=12, day=12)))

    # Specify month range
    assert 3 == len(tmp_work_dao.get_entries(date_range=(dt.date(2020, 12, 1), dt.date(2020, 12, 31))))

    # Specify year range for all entries that year
    years_entries: List[Record] = tmp_work_dao.get_entries(date_range=(dt.date(2020, 1, 1), dt.date(2020, 12, 31)))
    assert years_entries == sorted(entries_to_find_2020, key=lambda r: r.start)

    # fmt: on
