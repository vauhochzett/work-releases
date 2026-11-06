"""Unit tests for util.py"""

import datetime as dt
import random
import string
from pathlib import Path

import pytest  # pylint: disable-msg=import-error

from work.components.util import (
    Color,
    PrinTable,
    adjacent_dates,
    contains_capital_letter,
    fnmatch_smartcase,
    get_period,
    is_continuous_period,
    minutes_difference,
    pluralize,
    temporary_copy,
)


def test_contains_capital_letter():
    """Tests for util.contanis_capital_letter()"""
    for cap in string.ascii_uppercase + "ÄÖÜÂÓÙ":
        assert contains_capital_letter(cap)
    for low in string.ascii_lowercase + "äöüâóùß":
        assert not contains_capital_letter(low)


def test_fnmatch_strings():
    """Tests for util.fnmatch_strings() – aims not to test fnmatch.fnmatch"""
    assert fnmatch_smartcase("ABC", "abc")
    assert fnmatch_smartcase("de F gHi", "*f*hi")
    assert not fnmatch_smartcase("hij", "HIJ")
    assert not fnmatch_smartcase("kl M Nop", "*noP")
    assert fnmatch_smartcase("Straße", "straße")


# fmt: off



def test_minutes_difference():
    """Tests for util.minutes_difference()"""
    times_offsets: list[tuple[dt.datetime, float]] = [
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
        actual_diff: float = minutes_difference(start=left_time, end=right_time)
        assert expected_diff == actual_diff


# fmt: on


def test_get_period():
    """Tests for util.get_period()"""

    test_cases: list[tuple[dt.date, dt.date, list[dt.date]]] = [
        (
            dt.date(2018, 5, 28),
            dt.date(2018, 6, 3),
            [
                dt.date(2018, m, d)
                for d, m in zip([28, 29, 30, 31, 1, 2, 3], [5] * 4 + [6] * 3)
            ],
        ),
        (
            dt.date(2001, 12, 30),
            dt.date(2002, 2, 1),
            [dt.date(2001, 12, 30), dt.date(2001, 12, 31)]
            + [dt.date(2002, 1, d) for d in range(1, 32)]
            + [dt.date(2002, 2, 1)],
        ),
        # Corner case: Single day
        (dt.date(2100, 1, 31), dt.date(2100, 1, 31), [dt.date(2100, 1, 31)]),
        # Same date is allowed
        (dt.date(2022, 12, 10), dt.date(2022, 12, 10), [dt.date(2022, 12, 10)]),
    ]

    for input_start, input_end, expected_result in test_cases:
        actual_result = get_period(period_start=input_start, period_end=input_end)
        assert expected_result == actual_result

    # Start must be >= end
    with pytest.raises(ValueError):
        get_period(dt.date(2022, 12, 10), dt.date(2022, 12, 9))


def test_adjacent():
    """Tests for util.adjacent_dates()"""
    assert adjacent_dates(dt.date(2020, 3, 2), dt.date(2020, 3, 3))  # regular
    assert adjacent_dates(dt.date(2025, 5, 31), dt.date(2025, 6, 1))  # diff. months
    assert adjacent_dates(dt.date(2019, 12, 31), dt.date(2020, 1, 1))  # diff. years
    assert not adjacent_dates(dt.date(2023, 1, 1), dt.date(2023, 1, 3))
    assert not adjacent_dates(dt.date(2021, 2, 2), dt.date(2022, 2, 3))
    assert not adjacent_dates(dt.date(2015, 1, 1), dt.date(2016, 1, 1))


def test_is_continuous_period():
    """Tests for util.is_continuous_period()"""

    fully_continuous: list[list[dt.date]] = [
        [],
        [dt.date(2020, 3, 1)],
        [dt.date(2022, 2, 2), dt.date(2022, 2, 3)],
        [dt.date(1900, 5, d) for d in range(1, 11)],
        get_period(dt.date(1999, 11, 22), dt.date(2001, 10, 1)),
    ]

    for cont_period in fully_continuous:
        assert is_continuous_period(cont_period)

    interrupted_periods: list[list[dt.date]] = [
        [dt.date(2022, 2, 1), dt.date(2022, 2, 3)],
        [dt.date(1999, 12, 30), dt.date(2000, 1, 2)],
        [dt.date(1900, 5, d) for d in range(1, 11) if d != 5],
        list(reversed(get_period(dt.date(1999, 11, 22), dt.date(2001, 10, 1)))),
    ]

    for inter_period in interrupted_periods:
        assert not is_continuous_period(inter_period)


def test_pluralize():
    """Tests for util.pluralize()"""
    assert pluralize(0, "frank") == "0 franks"
    assert pluralize(1, "T") == "1 T"
    assert pluralize(10000, "mouse") == "10000 mouses"


def test_temporary_copy(tmp_path: Path):
    """Tests for util.temporary_copy()"""
    original: Path = tmp_path / "work"
    (original / "records").mkdir(parents=True)
    (original / "records" / "file").write_text("content")
    target: Path = tmp_path / "target"
    target.mkdir()
    (target / "file").write_text("content")
    # Also test with a symlink to make sure it's resolved.
    (original / "linked").symlink_to(target)

    copy: Path = temporary_copy(original, prefix="test-")
    assert copy.name == original.name
    assert copy.parent.name.startswith("test-")
    assert (copy / "records" / "file").read_text() == "content"

    # Changes to the copy do not affect the original
    (copy / "records" / "file").write_text("changed")
    (copy / "linked" / "file").write_text("changed")
    (copy / "new").touch()
    assert (original / "records" / "file").read_text() == "content"
    assert (target / "file").read_text() == "content"
    assert not (original / "new").exists()

    # A missing original results in no copy, but a usable parent directory
    missing_copy: Path = temporary_copy(tmp_path / "missing")
    assert not missing_copy.exists()
    assert missing_copy.parent.is_dir()


# Tests for the Color class


def test_color_regression():
    """Ensure the expected result for happy cases."""
    assert "\x1b[38;5;27mbla\x1b[0m" == Color.color("bla", Color.BLUE)
    assert "\x1b[48;5;242m  \x1b[0m" == Color.color("  ", Color.GRAY, True)


def test_color_clear():
    """Test clearing of color codes for difficult cases."""
    assert "bla" == Color.clear("\x1b[38;5;27mbla\x1b[0m")
    assert "" == Color.clear("\x1b[48;5;242m\x1b[0m")
    assert "      " == Color.clear(
        "\x1b[48;5;2m\x1b[4;5;3m \x1b[48;7;242m  \x1b[14;14;14m   "
    )
    assert "ls\r\nexamplefile.zip\r\n" == Color.clear(
        "ls\r\n\x1b[00m\x1b[01;31mexamplefile.zip\x1b[00m\r\n\x1b[01;31m"
    )
    assert "\tmu01bx100;;" == Color.clear("\t\u001b[0;35mmu01b\u001b[0mx100;;")


# Tests for the PrinTable class


def test_printable_basic():
    """Ensure that rows do not grow in size."""

    pt1: PrinTable = PrinTable()
    pt1_rows: list[list[str]] = [
        [],
        [""],
        [""] * 2,
        [""] * 3,
        ["", "123456789", "", "123456789"],
        [""] * 5,
        [""] * 100,
    ]
    for row in pt1_rows:
        pt1.add_row(row)

    for i, processed_row in enumerate(pt1.printable()):
        assert len(processed_row) == len(pt1_rows[i])


def test_printable_differing_length():
    """Ensure that cols of different input size are the same width after processing."""

    pt2: PrinTable = PrinTable()
    for row in [
        ["", "123456789", "", ""],
        ["123456789", "", "123456789", ""],
        ["", "", "", "123456789"],
    ]:
        pt2.add_row(row)

    for processed_row in pt2.printable():
        for col in processed_row:
            assert len("123456789") == len(col)


def test_printable_color_codes():
    """Ensure that color codes and space characters do not influence the length calculation."""

    pt3: PrinTable = PrinTable()
    base_row: list[str] = [
        "abcdefg ",
        " hijklmn",
        "\t op qr \n",
        "stuvwxyz y  x   w  v u  ",
    ]
    for row in [
        base_row.copy(),
        [
            Color.color(
                t,
                random.choice([Color.BLUE, Color.GRAY, Color.GREEN]),
                background=random.choice([True, False]),
            )
            for t in base_row
        ],
        [
            base_row[0][0:2]
            + Color.color(base_row[0][2:4], Color.RED)
            + base_row[0][4:],
            *base_row[1:3],
            "".join([Color.bold(t) for t in base_row[3].split(" ")]),
        ],
    ]:
        pt3.add_row(row)

    for processed_row in pt3.printable():
        for i, col in enumerate(processed_row):
            assert len(base_row[i]) == len(Color.clear(col))


def test_printable_spaces_only():
    """Ensure that spaces are counted correctly."""

    pt4: PrinTable = PrinTable()
    for row in [
        ["", " " * 1, " " * 2, " " * 3, " " * 4, " " * 5],
        [" " * 1, " " * 2, " " * 3, " " * 4, " " * 5, ""],
        [" " * 2, " " * 3, " " * 4, " " * 5, "", " " * 1],
        [" " * 3, " " * 4, " " * 5, "", " " * 1, " " * 2],
        [" " * 4, " " * 5, "", " " * 1, " " * 2, " " * 3],
        [" " * 5, "", " " * 1, " " * 2, " " * 3, " " * 4],
    ]:
        pt4.add_row(row)

    for processed_row in pt4.printable():
        assert [" " * 5] * 6 == processed_row


def test_cell_padding():
    """Ensure that cell padding works as intended."""

    pt5: PrinTable = PrinTable(padding="  ")
    for row in [
        ["abc", "def", "ghi"],
        ["", "", ""],
        ["", "somewheeeeere", ""],
        ["over the raiiiiiiinbow", "", ""],
    ]:
        pt5.add_row(row)

    expected_output = [
        "abc                       def              ghi",
        "",
        "                          somewheeeeere",
        "over the raiiiiiiinbow",
    ]

    for processed_row_str, expected_str in zip(pt5.printable_str(), expected_output):
        assert processed_row_str == expected_str

    pt6: PrinTable = PrinTable(padding="     ")
    for row in [
        ["over", "the", "rainbow"],
        ["so", "me", "where"],
    ]:
        pt6.add_row(row)

    pt6.add_line("=")

    for row in [
        ["so", "me", "where"],
        ["over", "the", "rainbow"],
    ]:
        pt6.add_row(row)

    expected_output = [
        "over          the          rainbow",
        "so            me           where",
        "==================================",
        "so            me           where",
        "over          the          rainbow",
    ]

    for processed_row_str, expected_str in zip(pt6.printable_str(), expected_output):
        assert processed_row_str == expected_str
