#!/usr/bin/env python3
"""Unit tests for container.py"""

import datetime as dt
import itertools
import os.path
import pathlib
from typing import cast

import pytest

from tests.test_helpers import fixture_tmp_work_dao  # noqa: F401
from work.components import container
from work.components.container import (
    OverlapError,
    ProtocolDay,
    ProtocolMeta,
    Record,
    Records,
    ShadowProtocolDay,
    SortError,
)
from work.components.dao.core import WorkDao


def test_overlaps_False():
    """Tests for Record().overlaps() in case it's False."""

    # False 1) Apart from each other
    records_apart: list[Record] = [
        Record(dt_today(8, 0), dt_today(9, 0)),
        Record(dt_today(10, 0), dt_today(12, 0)),
        Record(dt_today(14, 0), dt_today(15, 30)),
        Record(dt_today(15, 45), dt_today(16, 14)),
        Record(dt_today(16, 59), dt_today(17, 0)),
    ]

    for left, right in itertools.combinations(records_apart, 2):
        assert not left.overlaps(right) and not right.overlaps(left)

    # False 2) Touching
    records_touching: list[Record] = [
        Record(dt_today(8, 0), dt_today(9, 0)),
        Record(dt_today(9, 0), dt_today(10, 0)),
        Record(dt_today(10, 0), dt_today(12, 0)),
        Record(dt_today(12, 0), dt_today(13, 1)),
    ]

    for i in range(len(records_touching) - 1):
        left = records_touching[i]
        right = records_touching[i + 1]
        assert not left.overlaps(right) and not right.overlaps(left)

    # False 3) Different days
    records_different_days: list[tuple[Record, Record]] = [
        (
            Record(dt.datetime(2021, 9, 7, 8, 0), dt.datetime(2021, 9, 7, 9, 0)),
            Record(dt.datetime(2021, 9, 8, 8, 0), dt.datetime(2021, 9, 8, 9, 0)),
        ),
        (
            Record(dt.datetime(2021, 9, 1, 9, 0), dt.datetime(2021, 9, 1, 10, 0)),
            Record(dt.datetime(2022, 9, 1, 9, 0), dt.datetime(2022, 9, 1, 10, 0)),
        ),
        (
            Record(dt.datetime(2021, 1, 1, 4, 0), dt.datetime(2021, 1, 1, 5, 0)),
            Record(dt.datetime(2022, 2, 1, 4, 0), dt.datetime(2022, 2, 1, 5, 0)),
        ),
    ]

    for left, right in records_different_days:
        assert not left.overlaps(right) and not right.overlaps(left)


def test_overlaps_True():
    """Tests for Record().overlaps() in case it's True."""

    # True 1) Overlaps self
    record: Record = Record(dt_today(8, 0), dt_today(8, 1))
    assert record.overlaps(record)

    # True 2) Overlap from just one side
    record_to_overlap: Record = Record(dt_today(12, 0), dt_today(14, 0))
    records_overlap: list[Record] = [
        Record(dt_today(12, 0), dt_today(12, 1)),
        Record(dt_today(13, 59), dt_today(14, 0)),
        Record(dt_today(10, 0), dt_today(12, 15)),
        Record(dt_today(13, 30), dt_today(20, 0)),
        Record(dt_today(0, 0), dt_today(13, 59)),
        Record(dt_today(12, 15), dt_today(23, 59)),
    ]

    for other in records_overlap:
        assert record_to_overlap.overlaps(other) and other.overlaps(record_to_overlap)

    # True 3) Full overlap (subsumption)
    record_to_subsume: Record = Record(dt_today(12, 0), dt_today(14, 0))
    records_subsume: list[Record] = [
        Record(dt_today(11, 59), dt_today(14, 0)),
        Record(dt_today(11, 59), dt_today(14, 1)),
        Record(dt_today(12, 0), dt_today(14, 1)),
        Record(dt_today(11, 0), dt_today(15, 0)),
    ]

    for other in records_subsume:
        assert record_to_subsume.overlaps(other) and other.overlaps(record_to_subsume)


def test_touches_False():
    """Tests for Record().touches() in case it's False."""

    # False 1) Apart
    records_apart: list[Record] = [
        Record(dt_today(8, 0), dt_today(9, 0)),
        Record(dt_today(10, 0), dt_today(12, 0)),
        Record(dt_today(14, 0), dt_today(15, 30)),
        Record(dt_today(15, 45), dt_today(16, 14)),
        Record(dt_today(16, 59), dt_today(17, 0)),
    ]

    for left, right in itertools.combinations(records_apart, 2):
        assert not left.touches(right) and not right.touches(left)

    # False 2) Overlaps
    record_to_overlap: Record = Record(dt_today(12, 0), dt_today(14, 0))
    records_overlap: list[Record] = [
        Record(dt_today(10, 0), dt_today(12, 15)),
        Record(dt_today(13, 30), dt_today(20, 0)),
        Record(dt_today(0, 0), dt_today(13, 59)),
        Record(dt_today(12, 15), dt_today(23, 59)),
    ]

    for other in records_overlap:
        assert (
            False
            is record_to_overlap.touches(other)
            is other.touches(record_to_overlap)
        )


def test_touches_True():
    """Tests for Record().touches() in case it's True."""
    records_touching: list[Record] = [
        Record(dt_today(8, 0), dt_today(9, 0)),
        Record(dt_today(9, 0), dt_today(10, 0)),
        Record(dt_today(10, 0), dt_today(12, 0)),
        Record(dt_today(12, 0), dt_today(13, 1)),
        Record(dt_today(13, 1), dt_today(13, 2)),
        Record(dt_today(13, 2), dt_today(13, 59)),
        Record(dt_today(13, 59), dt_today(14, 0)),
    ]

    for i in range(len(records_touching) - 1):
        left = records_touching[i]
        right = records_touching[i + 1]
        assert left.touches(right) and right.touches(left)


# fmt: off


def test_merge():
    """ Tests for Record().merge() """

    # 1: No other field filled
    records_1: tuple[Record, Record] = (
        Record(start=dt_today( 7,  0), end=dt_today( 8,  0)),
        Record(start=dt_today( 8,  0), end=dt_today( 9,  0)),
    )
    result_1:Record = (
        Record(start=dt_today( 7,  0), end=dt_today( 9,  0))
    )

    # 2: Category is identical, order reversed
    records_2: tuple[Record, Record] = (
        Record(start=dt_today(13, 32), end=dt_today(14, 32), category="foo"),
        Record(start=dt_today(12, 32), end=dt_today(13, 32), category="foo"),
    )
    result_2:Record = (
        Record(start=dt_today(12, 32), end=dt_today(14, 32), category="foo")
    )

    # 3: Message is identical
    records_3: tuple[Record, Record] = (
        Record(start=dt_today(14, 14), end=dt_today(15, 15), message="bar"),
        Record(start=dt_today(15, 15), end=dt_today(23, 23), message="bar"),
    )
    result_3:Record = (
        Record(start=dt_today(14, 14), end=dt_today(23, 23), message="bar")
    )

    # 4: Both category and message are identical
    records_4: tuple[Record, Record] = (
        Record(start=dt_today( 1,  1), end=dt_today(12,  1), category="bar", message="of the foo"),
        Record(start=dt_today(12,  1), end=dt_today(22, 22), category="bar", message="of the foo"),
    )
    result_4:Record = (
        Record(start=dt_today( 1,  1), end=dt_today(22, 22), category="bar", message="of the foo")
    )

    # Mergeable cases should not raise and return the expected result
    mergeable_test_cases: list[tuple[tuple[Record, Record], Record]] = [
        (records_1, result_1),
        (records_2, result_2),
        (records_3, result_3),
        (records_2, result_2),
        (records_3, result_3),
        (records_4, result_4),
    ]

    for inputs, expected_output in mergeable_test_cases:
        input_a, input_b = inputs
        actual_output = input_a.merge(input_b)
        assert expected_output == actual_output

    # Unmergeable cases are expected to raise
    unmergeable_test_cases: list[tuple[Record, Record]] = [
        (
            Record(start=dt_today( 7,  0), end=dt_today( 8,  0)),
            Record(start=dt_today( 9,  0), end=dt_today(10,  0)),
        ),  # Time does not match, no other field filled
        (
            Record(start=dt_today(12,  0), end=dt_today(15,  0), category="Test"),
            Record(start=dt_today( 9, 15), end=dt_today(10, 10), message="Test"),
        ),  # Time does not match and other fields differ
        (
            Record(start=dt_today(15,  0), end=dt_today(22,  0), category="Test"),
            Record(start=dt_today( 0,  0), end=dt_today( 0, 15), category="Test"),
        ),  # Time does not match but other fields match
        (
            Record(start=dt_today(10,  0), end=dt_today(11,  0), category="bar", message="foo"),
            Record(start=dt_today(11,  0), end=dt_today(12,  0), category="foo", message="bar"),
        ),  # Time touches, but category and message differ
        (
            Record(start=dt_today(10,  0), end=dt_today(11,  0), category="foo", message="foo"),
            Record(start=dt_today(11,  0), end=dt_today(14,  0), category="bar", message="foo"),
        ),  # Time touches, but category differs
        (
            Record(start=dt_today(11,  0), end=dt_today(12,  0), category="foo", message="bar"),
            Record(start=dt_today(10,  0), end=dt_today(11,  0)),
        ),  # Time touches, but only one has set category and message
        (
            Record(start=dt_today( 7,  0), end=dt_today( 9,  0)),
            Record(start=dt_today( 8,  0), end=dt_today(10,  0)),
        ),  # Overlapping
        (
            Record(start=dt_today( 7,  0), end=dt_today( 9,  0)),
            Record(start=dt_today( 8,  0), end=dt_today(10,  0)),
        ),  # Encompassing
    ]

    for first, second in unmergeable_test_cases:
        with pytest.raises(Record.UnmergeableError):
            first.merge(second)


# fmt: on


def test_split_by_date():
    """Tests for Record.split_by_date()"""

    # Base case: No need to split
    start = dt.datetime(2024, 12, 13, 10, 10)
    end = start.replace(hour=11, minute=12)
    assert [Record(start, end)] == Record.split_by_date(start, end)

    # Check that category and message are preserved if *not* split
    cat, msg = "project-a", "A short message!"
    assert [Record(start, end, cat, msg)] == Record.split_by_date(start, end, cat, msg)

    # Edge case: Midnight (from the left)
    start = dt.datetime(2027, 5, 5, 23, 59)
    end = start.replace(day=start.day + 1, hour=0, minute=0)
    assert [Record(start, end)] == Record.split_by_date(start, end)

    # Edge case: Midnight (from the right)
    start = dt.datetime(2015, 2, 15, 0, 0)
    end = start.replace(minute=1)
    assert [Record(start, end)] == Record.split_by_date(start, end)

    # Split over two dates
    start = dt.datetime(2023, 2, 3, 23, 0)
    end = start.replace(day=start.day + 1, hour=1)
    split = end.replace(hour=0, minute=0)
    assert Record.split_by_date(start, end) == [
        Record(start, split),
        Record(split, end),
    ]

    # Edge case: Split at month border
    start = dt.datetime(2025, 2, 28, 23, 35)
    end = dt.datetime(2025, 3, 1, 1, 12)
    split = dt.datetime(2025, 3, 1, 0, 0)
    assert Record.split_by_date(start, end) == [
        Record(start, split),
        Record(split, end),
    ]

    # Split over three dates
    start = dt.datetime(2020, 2, 20, 10, 55)
    end = start.replace(day=start.day + 2)
    split1 = start.replace(day=start.day + 1, hour=0, minute=0)
    split2 = split1 + dt.timedelta(days=1)
    assert Record.split_by_date(start, end) == [
        Record(start, split1),
        Record(split1, split2),
        Record(split2, end),
    ]

    # Splitting preserves category and message
    for record in Record.split_by_date(start, end, cat, msg):
        assert record.category == cat and record.message == msg


## Records ##


def _mk_rec(
    year: int,
    month: int,
    day: int,
    start_h: int,
    start_m: int,
    end_h: int,
    end_m: int,
    category: str = "",
    message: str = "",
):
    return Record(
        start=dt.datetime(year, month, day, start_h, start_m),
        end=dt.datetime(year, month, day, end_h, end_m),
        category=category,
        message=message,
    )


def test_records_setitem():
    """Regression tests for Records().append()"""

    records: Records = Records()

    # Pre-fill (must not raise)
    for new in [
        _mk_rec(2030, 1, 2, 12, 0, 12, 30),
        _mk_rec(2030, 1, 2, 12, 30, 13, 0, category="wrong"),
        _mk_rec(2030, 1, 2, 14, 12, 15, 29, message="why not"),
        _mk_rec(2030, 1, 2, 17, 59, 18, 0, "me"),
    ]:
        records.append(new)

    ## Error cases ##

    # Wrong position
    with pytest.raises(SortError):
        records[1] = _mk_rec(2030, 1, 2, 19, 0, 20, 0)

    # Overlaps
    with pytest.raises(OverlapError):
        records[-1] = _mk_rec(2030, 1, 2, 15, 0, 18, 0, "me")

    # Both wrongly sorted and overlapping
    with pytest.raises(SortError):
        records[0] = _mk_rec(2030, 1, 2, 17, 45, 18, 15, category="also overlaps")

    ## Happy cases ##

    # Can replace while maintaining sort order and not overlapping
    records[1] = (second := _mk_rec(2030, 1, 2, 12, 30, 12, 59, category="fixed"))

    # Can insert at the beginning
    records[0] = (first := _mk_rec(2030, 1, 2, 10, 0, 12, 30))

    # Can insert at and count from the back
    records[-1] = (fourth := _mk_rec(2030, 1, 2, 18, 59, 19, 0, "me", "too"))
    records[-2] = (third := _mk_rec(2030, 1, 2, 14, 30, 15, 30, category="hey"))

    # Ensure that the key transformation correctly translated.
    assert [records[i] for i in range(len(records))] == [first, second, third, fourth]


def test_records_append():
    """Regression tests for Records().append()"""

    records: Records = Records()

    # Empty – can add any record
    records.append(_mk_rec(2025, 9, 21, 18, 45, 19, 0, "project"))

    # Can add record after the previous, even on a different date
    records.append(_mk_rec(2025, 9, 22, 1, 0, 2, 0, message="hello"))

    # Can add a touching record
    records.append(_mk_rec(2025, 9, 22, 2, 0, 3, 30, category="fun"))

    ## Error cases ##

    # Entry that should be at an earlier position
    with pytest.raises(SortError):
        records.append(_mk_rec(2025, 9, 21, 20, 0, 21, 0))

    # Entry that overlaps the previous
    with pytest.raises(OverlapError):
        records.append(_mk_rec(2025, 9, 22, 3, 0, 4, 0, message="overlap"))

    # Entry that should be at an earlier position *and* overlaps
    with pytest.raises(SortError):
        records.append(_mk_rec(2025, 9, 22, 1, 30, 1, 45, message="hello"))


def test_records_to_list():
    """Regression tests for Records().to_list()"""

    records: Records = Records()
    entries = [
        _mk_rec(2030, 1, 2, 12, 0, 12, 30),
        _mk_rec(2030, 1, 2, 12, 30, 13, 0, category="wrong"),
        _mk_rec(2030, 1, 2, 14, 12, 15, 29, message="why not"),
        _mk_rec(2030, 1, 2, 17, 59, 18, 0, "me"),
    ]

    # Pre-fill (must not raise)
    for new in entries:
        records.append(new)

    assert records.to_list() == entries


## ProtocolMeta ##


def test_relative_path():
    """Regression tests for ProtocolMeta.relative_path()"""

    # relative_path(year:int = None, month:int = None, day:int = None)

    test_cases: list[tuple[int | None, int | None, int | None, str]] = [
        # Some corner cases
        (2000, 1, 1, os.path.join("2000", "01", "01.wprot")),
        (2020, 2, 29, os.path.join("2020", "02", "29.wprot")),
        (2100, 12, 31, os.path.join("2100", "12", "31.wprot")),
        # Full paths (normal)
        (2019, 3, 9, os.path.join("2019", "03", "09.wprot")),
        (2019, 10, 15, os.path.join("2019", "10", "15.wprot")),
        # Year + month: Directory, so it ends in a slash
        (1999, 4, None, os.path.join("1999", "04/")),
        (2018, 10, None, os.path.join("2018", "10/")),
        # Year: Directory, so it ends in a slash
        (1900, None, None, os.path.join("1900/")),
        (2099, None, None, os.path.join("2099/")),
    ]

    for y, m, d, expected_result in test_cases:
        actual_result = ProtocolMeta.relative_path(year=y, month=m, day=d)
        assert expected_result == actual_result

    # We always need all higher-order values; for month, we need year; for day, we need month and year.
    # Accordingly, these cases should all raise a ValueError.
    throwing_test_cases: list[tuple[int | None, int | None, int | None]] = [
        (None, 1, None),
        (None, None, 1),
        (None, 12, 1),
        (2020, None, 25),
    ]

    for y, m, d in throwing_test_cases:
        with pytest.raises(ValueError):
            ProtocolMeta.relative_path(year=y, month=m, day=d)


## ShadowProtocolDay ##


def test_shadow_copy(tmp_work_dao: WorkDao):
    """Regression tests for ShadowProtocolDay.copy(other)"""
    tmp_work_dao.add_protocol_entry(dt_today(10, 0), dt_today(11, 0), "", "")
    tmp_work_dao.add_protocol_entry(dt_today(11, 0), dt_today(11, 30), "cat", "")
    tmp_work_dao.add_protocol_entry(dt_today(13, 0), dt_today(14, 30), "", "")
    tmp_work_dao.add_protocol_entry(dt_today(14, 30), dt_today(14, 31), "c", "m")
    tmp_work_dao.add_protocol_entry(dt_today(21, 19), dt_today(23, 32), "", "yep!")
    entry_container = tmp_work_dao.get_container(dt.date.today())
    assert len(list(entry_container.entries)) == 5
    shadow = ShadowProtocolDay.copy(cast(ProtocolDay, entry_container))
    for o_entry in entry_container.entries:
        assert o_entry in shadow.entries
    for s_entry in shadow.entries:
        assert s_entry in entry_container.entries


def test_shadow_overwrite(tmp_work_dao: WorkDao):
    """Regression tests for ShadowProtocolDay().overwrite(other)"""
    shadow = ShadowProtocolDay(dt.date.today())
    shadow.add(Record(dt_today(4, 0), dt_today(5, 0), "a", ""))
    shadow.add(Record(dt_today(12, 0), dt_today(12, 1), "", ""))
    shadow.add(Record(dt_today(13, 0), dt_today(14, 0), "", ""))
    shadow.add(Record(dt_today(14, 0), dt_today(14, 1), "c", "m"))
    shadow.add(Record(dt_today(22, 59), dt_today(23, 59), "", ""))
    entry_container = tmp_work_dao.get_container(dt.date.today())
    shadow.overwrite(cast(ProtocolDay, entry_container))
    assert len(list(entry_container.entries)) == 5
    for o_entry in entry_container.entries:
        assert o_entry in shadow.entries
    for s_entry in shadow.entries:
        assert s_entry in entry_container.entries


# fmt: off

## Module-level functions ##


def test_sort_and_merge():
    """Regression tests for sort_and_merge()"""
    # Corner case: Just one record
    one_record_list: list[Record] = [
        Record(start=dt_today(12, 0), end=dt_today(13, 0)),
    ]

    # Corner case: Do nothing
    records_nothing: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  0)), # 1 hour later
        Record(start=dt_today(13,  1), end=dt_today(15, 59)), # 1 minute later (0 -> 1)
        Record(start=dt_today(16,  0), end=dt_today(22, 35)), # 1 minute later (59 -> 0)
        Record(start=dt_today(23,  5), end=dt_today(23, 30)), # 30 minutes later
    ]

    # Touching, wrong sorting; end is problematic
    records_1: list[Record] = [
        Record(start=dt_today( 9,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today( 7,  0), end=dt_today( 9,  0)), # Wrong sorting, touching
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(15,  3), end=dt_today(15, 58)), # Wrong sorting, no overlap
        Record(start=dt_today(15,  0), end=dt_today(15,  3)), # Wrong sorting, touching
    ]
    records_1_result: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)), # Sort 2 to front, merge with 0
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)), # Sort 4 to middle, sort 5 to middle, merge with 4
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
    ]

    # Sorting, merging all, both corners affected; many touches, leads to one entry
    records_2_all: list[Record] = [
        Record(start=dt_today( 8,  0), end=dt_today(10,  1)),
        Record(start=dt_today( 7, 12), end=dt_today( 7, 45)), # Wrong sorting (not repeated below if applicable)
        Record(start=dt_today(23, 50), end=dt_today(23, 59)),
        Record(start=dt_today(12, 20), end=dt_today(12, 21)),
        Record(start=dt_today(10,  1), end=dt_today(12, 20)), # Wrong sorting, touching both 10:01 and 12:20
        Record(start=dt_today( 7,  0), end=dt_today( 7, 12)), # Touch first on the right
        Record(start=dt_today(14, 17), end=dt_today(14, 47)),
        Record(start=dt_today(14, 47), end=dt_today(23, 50)), # Encompass and touch both 14:47 and 23:50
        Record(start=dt_today( 0,  0), end=dt_today( 0, 15)),
        Record(start=dt_today( 0, 15), end=dt_today( 7,  0)), # Touch 0:15 left and 7:00 right
        Record(start=dt_today( 7, 45), end=dt_today( 8,  0)), # Touch 7:45 left and 8:00 right
        Record(start=dt_today(12, 21), end=dt_today(14, 17)), # Touch 12:21 left and 14:17 right (connects all entries)
    ]
    records_2_result: list[Record] = [
        Record(start=dt_today( 0,  0), end=dt_today(23, 59)),
    ]

    # Corner case: Just sorting
    records_3_sorting: list[Record] = [
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(22, 45), end=dt_today(23, 45)),
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
    ]
    records_3_result: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(22, 45), end=dt_today(23, 45)),
    ]

    # Corner case: Just merging, but ends unaffected
    records_4_merging: list[Record] = [
        Record(start=dt_today( 4, 30), end=dt_today( 5, 15)), # No merging
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(10,  0), end=dt_today(11,  0)),
        Record(start=dt_today(11,  0), end=dt_today(14,  0)),
        Record(start=dt_today(14,  0), end=dt_today(17, 30)),
        Record(start=dt_today(22, 30), end=dt_today(23, 30)), # No merging
    ]
    records_4_result: list[Record] = [
        Record(start=dt_today( 4, 30), end=dt_today( 5, 15)),
        Record(start=dt_today( 7,  0), end=dt_today(17, 30)),
        Record(start=dt_today(22, 30), end=dt_today(23, 30)),
    ]

    test_cases: list[tuple[list[Record], list[Record]]] = [
        ([],                []),  # Corner case: empty list
        (one_record_list,   one_record_list),
        (records_1,         records_1_result),
        (records_nothing,   records_nothing),
        (records_2_all,     records_2_result),
        (records_3_sorting, records_3_result),
        (records_4_merging, records_4_result),
    ]

    for input_list, expected_output in test_cases:
        actual_output = container.sort_and_merge(entries=input_list)
        assert expected_output == actual_output


def test_sort_and_merge_exception():
    """ Test that sort_and_merge() raises if entries overlap. """

    # Overlapping by one minute from left
    records_1: list[Record] = [
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 57), end=dt_today(16,  1)),
    ]

    # Overlapping by one minute from the right (after sort)
    records_2: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today( 6,  0), end=dt_today( 7,  1)),
    ]

    # Encompassing
    records_3: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today( 8,  0)),
        Record(start=dt_today( 6,  0), end=dt_today(10,  0)),
    ]

    # Just one overlap in a long list to sort
    records_4: list[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today( 6, 45), end=dt_today( 7, 15)),
    ]

    test_cases: list[list[Record]] = [
        records_1, records_2, records_3, records_4
    ]

    for input_list in test_cases:
        with pytest.raises(container.OverlapError):
            container.sort_and_merge(entries=input_list)


def dt_today(hour: int, minute: int) -> dt.datetime:
    """Create datetime with today's date and the given hour and minute."""
    return dt.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)


# fmt: on
# Following: Tests for file parsing functionality


def test_file_parsing_valid(tmp_path: pathlib.Path):
    """Regression tests for exemplary valid file contents."""

    valid_file_1: list[str] = [
        "2021-08-30 10:00,2021-08-30 11:00,,\n",
        "2021-08-30 11:00,2021-08-30 11:30,something,\n",
        "2021-08-30 11:30,2021-08-30 12:00,,other\n",
        "2021-08-30 13:00,2021-08-30 14:00,this,or the other\n",
        '2021-08-30 14:00,2021-08-30 19:09,,"So "" fascinating"\n',
    ]
    vday1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2021, 8, 30), contents=valid_file_1
    )

    # Newline is not required
    vday2: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 11),
        contents=["2001-09-11 09:30,2001-09-11 11:00,,"],
    )

    for vday in [vday1, vday2]:
        # On iteration, the file is parsed and its content verified by ProtocolDay.
        # Here, we ensure that no error is raised.
        list(vday.entries)


def test_file_parsing_valid_newlines(tmp_path: pathlib.Path):
    """Verify that the file parsing allows different newline variants."""

    # Various newline variants
    vday_newlines: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 12),
        contents=[
            "2001-09-12 09:30,2001-09-12 11:00,,\n",
            "2001-09-12 11:01,2001-09-12 11:02,yep,abc\tdef\r\n",
            "2001-09-12 12:00,2001-09-12 13:00,,\n",
            "2001-09-12 13:00,2001-09-12 13:01,rn,\r\n",
        ],
    )
    vday_newlines_entries = vday_newlines.entries
    assert 4 == len(vday_newlines_entries)
    assert (
        vday_newlines_entries[-1].category == "rn"
        and vday_newlines_entries[-1].message == ""
    )


def test_file_parsing_unsorted(tmp_path: pathlib.Path):
    """Ensure raising on unsorted files."""

    vday_unsorted: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2021, 8, 31),
        contents=[
            "2021-08-31 11:00,2021-08-31 11:30,something,\n",
            "2021-08-31 10:00,2021-08-31 11:00,,\n",  # unsorted
            "2021-08-31 11:30,2021-08-31 12:00,,other\n",
            '2021-08-31 14:00,2021-08-31 19:09,,"So "" fascinating"\n',  # unsorted
            "2021-08-31 13:00,2021-08-31 14:00,this,or the other\n",
        ],
    )

    with pytest.raises(IOError, match="sorted"):
        list(vday_unsorted.entries)


def test_file_parsing_empty_files(tmp_path: pathlib.Path):
    """Ensure raising on empty files."""

    iday_empty_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2019, 1, 2), contents=[]
    )
    iday_empty_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2019, 1, 3), contents=[""]
    )
    empty_files: list[ProtocolDay] = [iday_empty_0, iday_empty_1]
    for empty_day in empty_files:
        with pytest.raises(IOError, match="[Ee]mpty protocol file"):
            list(empty_day.entries)


def test_file_parsing_invalid_start_after_end(tmp_path: pathlib.Path):
    """Ensure raising on files where a record start lies after the end."""

    invalid_sae_0: list[str] = [
        "2022-10-14 11:00,2022-10-14 10:00,,\n",  # start after end
    ]
    iday_s_after_e_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2022, 10, 14), contents=invalid_sae_0
    )
    invalid_sae_1: list[str] = [
        "2022-10-15 10:00,2022-10-15 11:00,,\n",
        "2022-10-15 11:00,2022-10-15 11:30,something,\n",
        "2022-10-15 11:30,2022-10-15 12:00,,other\n",
        "2022-10-15 13:00,2022-10-15 14:00,this,or the other\n",
        '2022-10-15 19:10,2022-10-15 19:09,,"So "" fascinating"\n',  # start after end
    ]
    iday_s_after_e_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2022, 10, 15), contents=invalid_sae_1
    )
    for s_after_e_day in [iday_s_after_e_0, iday_s_after_e_1]:
        with pytest.raises(
            IOError,
            match="Record start has to lie before its end",
        ):
            list(s_after_e_day.entries)


def test_file_parsing_invalid_dates(tmp_path: pathlib.Path):
    """Ensure raising on files where a date is invalid."""

    invalid_date_0: list[str] = [
        "2000-01-01 09:30,2000-01-01 11:00,could it be?,\n",
        "2000-01-01 15:15,2000-01-01 15:17,could it be?,\n",
        "2000-01-02 19:10,2000-01-02 19:59,,or the other\n",  # date does not match path
        "2000-01-01 23:30,2000-01-01 23:45,this,or the other\n",
    ]
    iday_date_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2000, 1, 1), contents=invalid_date_0
    )
    invalid_date_1: list[str] = [
        "2000-01-02 09:30,2000-01-03 11:00,could it be?,\n",  # start and end date differ
    ]
    iday_date_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2000, 1, 2), contents=invalid_date_1
    )
    invalid_date_2: list[str] = [
        "2000-01-04 09:30,2000-01-04 11:00,could it be?,\n",
        "2000-01-02 15:15,2000-01-02 15:17,could it be?,\n",  # both dates do not match path
        "2000-01-04 19:10,2000-01-04 19:59,,or the other\n",
    ]
    iday_date_2: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2000, 1, 4), contents=invalid_date_2
    )
    for inv_date_day in [iday_date_0, iday_date_1, iday_date_2]:
        with pytest.raises(
            IOError,
            match="date",
        ):
            list(inv_date_day.entries)


def test_file_parsing_corrupt_file(tmp_path: pathlib.Path):
    """Ensure raising on files where a file is corrupted."""

    iday_corrupt_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2022, 10, 20),
        contents=["\n"],  # completely empty
    )
    iday_corrupt_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2022, 10, 19),
        contents=[
            "2022-10-19 12:01,2022-10-19 22:02,,\n",
            "\n",
            "\n",
        ],  # multiple empty lines
    )
    iday_corrupt_2: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 18),
        contents=[
            "2022-10-18 10:00,2022-10-18 11:00,,\n",
            "2022-10-18 11:00,2022-10-18 11:30,something,\n",
            "\n",  # empty line
            "2022-10-18 13:00,2022-10-18 14:00,this,or the other\n",
            '2022-10-18 14:00,2022-10-18 19:09,,"So "" fascinating"\n',
        ],
    )
    for corrupt_day in [
        iday_corrupt_0,
        iday_corrupt_1,
        iday_corrupt_2,
    ]:
        with pytest.raises(IOError):
            list(corrupt_day.entries)


def test_file_parsing_invalid_or_missing_dates(tmp_path: pathlib.Path):
    """Ensure raising on files where the dates are invalid or missing."""
    iday_invdate_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 13),
        contents=[",2001-09-13 11:00,,\n"],  # empty start
    )
    iday_invdate_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 14),
        contents=["2001-09-14 09:30,,,\n"],  # empty end
    )
    iday_invdate_2: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 15),
        contents=[",,,\n"],  # all fields empty (start and end are required)
    )
    iday_invdate_3: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 16),
        contents=[",,category,message\n"],  # only category and message
    )
    iday_invdate_4: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path,
        date=dt.date(2001, 9, 17),
        contents=[
            "2001-09-17 11:00,2001-09-17 11:30,something,\n",
            "2001-09-17 10:00,,,\n",  # empty end
        ],
    )
    for invdateday in [
        iday_invdate_0,
        iday_invdate_1,
        iday_invdate_2,
        iday_invdate_3,
        iday_invdate_4,
    ]:
        with pytest.raises(IOError, match="does not match format"):
            list(invdateday.entries)


def test_file_parsing_overlapping_entries(tmp_path: pathlib.Path):
    """Ensure raising on files where entries overlap."""

    overlapping_0: list[str] = [
        "2017-10-15 09:30,2017-10-15 11:00,could it be?,\n",
        "2017-10-15 10:15,2017-10-15 15:17,could it be?,\n",  # overlaps previous
        "2017-10-15 19:10,2017-10-15 19:59,,or the other\n",
        "2017-10-15 19:57,2017-10-15 19:58,this,or the other\n",  # overlaps previous
    ]
    ovl_pd_0: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2017, 10, 15), contents=overlapping_0
    )
    overlapping_1: list[str] = [
        "2021-05-06 09:30,2021-05-06 11:00,could it be?,\n",
        "2021-05-06 10:59,2021-05-06 11:00,,yes it could\n",
    ]
    ovl_pd_1: ProtocolDay = _create_protocol_day_and_its_path_and_contents(
        root=tmp_path, date=dt.date(2021, 5, 6), contents=overlapping_1
    )
    for overlapping_day in [ovl_pd_0, ovl_pd_1]:
        with pytest.raises(IOError, match="overlapping"):
            list(overlapping_day.entries)


def _create_protocol_day_and_its_path_and_contents(
    root: pathlib.Path, date: dt.date, contents: list[str]
) -> ProtocolDay:
    """Create instance, ensure its path exists, write to the file."""
    p_day: ProtocolDay = ProtocolDay(
        root_directory=root,
        date=date,
    )

    p_day.path.parent.mkdir(parents=True, exist_ok=True)
    if p_day.path.exists():
        raise RuntimeError("Caution: You wanted to create the same file twice!")
    with open(p_day.path, "w", encoding="utf-8", newline="\n") as p_file:
        p_file.writelines(contents)

    return p_day
