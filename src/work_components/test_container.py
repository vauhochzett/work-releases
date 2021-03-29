#!/usr/bin/env python3
""" Unit tests for container.py """

import datetime as dt
import os.path
from typing import List, Optional, Tuple

import pytest

import work_components.container as container
from work_components.container import ProtocolMeta, Record


# fmt: off


def test_merge():
    """ Tests for Record().merge() """

    # 1: Touching and no other field filled
    records_1:Tuple[Record, Record] = (
        Record(start=dt_today( 7,  0), end=dt_today( 8,  0)),
        Record(start=dt_today( 8,  0), end=dt_today( 9,  0)),
    )
    result_1:Record = (
        Record(start=dt_today( 7,  0), end=dt_today( 9,  0))
    )

    # 2: Overlapping and no other field filled
    records_2:Tuple[Record, Record] = (
        Record(start=dt_today( 7,  0), end=dt_today( 9,  0)),
        Record(start=dt_today( 8,  0), end=dt_today(10,  0)),
    )
    result_2:Record = (
        Record(start=dt_today( 7,  0), end=dt_today(10,  0))
    )

    # 3: Encompassing and no other field filled (reverse order)
    records_3:Tuple[Record, Record] = (
        Record(start=dt_today( 8,  0), end=dt_today(22, 45)),
        Record(start=dt_today(12,  0), end=dt_today(15, 30)),
    )
    result_3:Record = (
        Record(start=dt_today( 8,  0), end=dt_today(22, 45))
    )

    # 4: Touching and category is identical (reverse order)
    records_4:Tuple[Record, Record] = (
        Record(start=dt_today(13, 32), end=dt_today(14, 32), category="foo"),
        Record(start=dt_today(12, 32), end=dt_today(13, 32), category="foo"),
    )
    result_4:Record = (
        Record(start=dt_today(12, 32), end=dt_today(14, 32), category="foo")
    )

    # 5: Overlapping and message is identical
    records_5:Tuple[Record, Record] = (
        Record(start=dt_today(14, 14), end=dt_today(22, 22), message="bar"),
        Record(start=dt_today(15, 15), end=dt_today(23, 23), message="bar"),
    )
    result_5:Record = (
        Record(start=dt_today(14, 14), end=dt_today(23, 23), message="bar")
    )

    # 6: Encompassing and both category and message are identical
    records_6:Tuple[Record, Record] = (
        Record(start=dt_today(11, 59), end=dt_today(12,  1), category="bar", message="of the foo"),
        Record(start=dt_today( 1,  1), end=dt_today(22, 22), category="bar", message="of the foo"),
    )
    result_6:Record = (
        Record(start=dt_today( 1,  1), end=dt_today(22, 22), category="bar", message="of the foo")
    )

    # Mergeable cases should not raise and return the expected result
    mergeable_test_cases:Tuple[Tuple[Record, Record], Record] = [
        (records_1, result_1),
        (records_2, result_2),
        (records_3, result_3),
        (records_4, result_4),
        (records_5, result_5),
        (records_6, result_6),
    ]

    for inputs, expected_output in mergeable_test_cases:
        input_a, input_b = inputs
        actual_output = input_a.merge(input_b)
        assert expected_output == actual_output

    # Unmergeable cases are expected to raise
    unmergeable_test_cases:List[Tuple[Record, Record]] = [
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
            Record(start=dt_today(10,  0), end=dt_today(12,  0), category="foo", message="foo"),
            Record(start=dt_today(11,  0), end=dt_today(14,  0), category="bar", message="foo"),
        ),  # Time overlaps, but category differs
        (
            Record(start=dt_today(11,  0), end=dt_today(12,  0), category="foo", message="bar"),
            Record(start=dt_today(10,  0), end=dt_today(14,  0)),
        ),  # Time encompasses, but only one has set category and message
    ]

    for first, second in unmergeable_test_cases:
        with pytest.raises(Record.UnmergeableError):
            first.merge(second)


def test_relative_path():
    """ Regression tests for ProtocolMeta.relative_path() """

    # relative_path(year:int = None, month:int = None, day:int = None)

    test_cases:List[Tuple[Optional[int], Optional[int], Optional[int], str]] = [
        # Some corner cases
        (2000,  1,  1, os.path.join("2000", "01", "01.wprot")),
        (2020,  2, 29, os.path.join("2020", "02", "29.wprot")),
        (2100, 12, 31, os.path.join("2100", "12", "31.wprot")),
        # Full paths (normal)
        (2019,  3,  9, os.path.join("2019", "03", "09.wprot")),
        (2019, 10, 15, os.path.join("2019", "10", "15.wprot")),
        # Year + month: Directory, so it ends in a slash
        (1999,  4, None, os.path.join("1999", "04/")),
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
    throwing_test_cases:List[Tuple[Optional[int], Optional[int], Optional[int]]] = [
        (None, 1, None),
        (None, None, 1),
        (None, 12, 1),
        (2020, None, 25),
    ]

    for y, m, d in throwing_test_cases:
        with pytest.raises(ValueError):
            ProtocolMeta.relative_path(year=y, month=m, day=d)


def test_sort_and_merge():
    # Corner case: Just one record
    one_record_list:List[Record] = [
        Record(start=dt_today(12, 0), end=dt_today(13, 0)),
    ]

    # Corner case: Do nothing
    records_nothing:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  0)), # 1 hour later
        Record(start=dt_today(13,  1), end=dt_today(15, 59)), # 1 minute later (0 -> 1)
        Record(start=dt_today(16,  0), end=dt_today(22, 35)), # 1 minute later (59 -> 0)
        Record(start=dt_today(23,  5), end=dt_today(23, 30)), # 30 minutes later
    ]

    # Touching, wrong sorting; end is problematic
    records_1:List[Record] = [
        Record(start=dt_today( 9,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today( 7,  0), end=dt_today( 9,  0)), # Wrong sorting, touching
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(15,  3), end=dt_today(15, 58)), # Wrong sorting, no overlap
        Record(start=dt_today(15,  0), end=dt_today(15,  3)), # Wrong sorting, touching
    ]
    records_1_result:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)), # Sort 2 to front, merge with 0
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)), # Sort 4 to middle, sort 5 to middle, merge with 4
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
    ]

    # Sorting, merging all, both corners affected; many touches, leads to one entry
    records_2_all:List[Record] = [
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
    records_2_result:List[Record] = [
        Record(start=dt_today( 0,  0), end=dt_today(23, 59)),
    ]

    # Corner case: Just sorting
    records_3_sorting:List[Record] = [
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(22, 45), end=dt_today(23, 45)),
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
    ]
    records_3_result:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today(22, 45), end=dt_today(23, 45)),
    ]

    # Corner case: Just merging, but ends unaffected
    records_4_merging:List[Record] = [
        Record(start=dt_today( 4, 30), end=dt_today( 5, 15)), # No merging
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(10,  0), end=dt_today(11,  0)),
        Record(start=dt_today(11,  0), end=dt_today(14,  0)),
        Record(start=dt_today(14,  0), end=dt_today(17, 30)),
        Record(start=dt_today(22, 30), end=dt_today(23, 30)), # No merging
    ]
    records_4_result:List[Record] = [
        Record(start=dt_today( 4, 30), end=dt_today( 5, 15)),
        Record(start=dt_today( 7,  0), end=dt_today(17, 30)),
        Record(start=dt_today(22, 30), end=dt_today(23, 30)),
    ]

    test_cases:List[Tuple[List[Record], List[Record]]] = [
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
    records_1:List[Record] = [
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 57), end=dt_today(16,  1)),
    ]

    # Overlapping by one minute from the right (after sort)
    records_2:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today( 6,  0), end=dt_today( 7,  1)),
    ]

    # Encompassing
    records_3:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today( 8,  0)),
        Record(start=dt_today( 6,  0), end=dt_today(10,  0)),
    ]

    # Just one overlap in a long list to sort
    records_4:List[Record] = [
        Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
        Record(start=dt_today(11,  0), end=dt_today(13,  1)),
        Record(start=dt_today(15,  0), end=dt_today(15, 58)),
        Record(start=dt_today(15, 59), end=dt_today(16,  1)),
        Record(start=dt_today( 6, 45), end=dt_today( 7, 15)),
    ]

    test_cases:List[List[Record]] = [
        records_1, records_2, records_3, records_4
    ]

    for input_list in test_cases:
        with pytest.raises(ValueError):
            container.sort_and_merge(entries=input_list)


def dt_today(hour:int, minute:int) -> dt.datetime:
    return dt.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
