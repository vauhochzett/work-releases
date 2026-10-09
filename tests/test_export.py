#!/usr/bin/env python3
"""Unit tests for container.py"""

import datetime as dt
import pathlib
from io import StringIO
from unittest.mock import MagicMock

import pytest

from work.components import consts, export
from work.components.container import Record
from work.components.dao.recess import Holiday, RecessDao, Vacation

EXPECTED_HOURS: dict[str, float] = dict.fromkeys(consts.WEEKDAYS, 8.0)


@pytest.fixture(name="recess_dao_mock")
def recess_dao_mock_fixture():
    """Create a mocked RecessDao."""

    recess_dao_mock = MagicMock()
    recess_dao_mock.get_recesses_for.return_value = []

    return recess_dao_mock


@pytest.fixture(name="tmp_recess_dao")
def tmp_recess_dao_fixture(tmp_path: pathlib.Path) -> RecessDao:
    """Create a RecessDao in a temporary directory."""
    return RecessDao(tmp_path)


# High-level interface #


def test_tng_export_nothing():
    """Corner case of an empty selection."""

    target = StringIO()
    export.Exporter(target, dict()).tng(
        MagicMock(), merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == ""


def test_tng_export_base(recess_dao_mock):
    """Ensure the TNG export works as expected in the base case."""

    to_export: dict[dt.date, list[Record]] = {}

    date = dt.date(2025, 9, 20)
    _add(
        to_export,
        date,
        [
            (10, 0, 12, 0, "", ""),
            (13, 12, 15, 39, "project", "Did some work."),
            (15, 39, 15, 59, "s o m e ", "BODY!"),
        ],
    )
    # An entry touching midnight, which requires special handling.
    to_export[date].append(
        Record(
            dt.datetime.combine(date, dt.time(22, 0)),
            dt.datetime.combine(date + dt.timedelta(days=1), dt.time(0, 0)),
            "project",
            "Ends at midnight.",
        )
    )

    expected: str = (
        "* Sa. 20.09.\n"
        "10:00 - 12:00  \n"
        "13:12 - 15:39 project Did some work.\n"
        "15:39 - 15:59 s o m e BODY!\n"
        "22:00 - 24:00 project Ends at midnight.\n"
    )

    target = StringIO()
    export.Exporter(target, to_export).tng(
        recess_dao_mock, merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == expected


@pytest.mark.parametrize(
    "entries, expected_export",
    [
        pytest.param([], "08:00 - 12:00 urlaub \n", id="no-records"),
        pytest.param(
            [(12, 0, 13, 0, "admin", ""), (14, 30, 17, 45, "proj", "123")],
            "08:00 - 12:00 urlaub \n12:00 - 13:00 admin \n14:30 - 17:45 proj 123\n",
            id="records-right-after-vacation",
        ),
        pytest.param(
            [(13, 15, 14, 0, "meet", "sync"), (14, 0, 18, 30, "dev", "fix #42")],
            "08:00 - 12:00 urlaub \n13:15 - 14:00 meet sync\n14:00 - 18:30 dev fix #42\n",
            id="records-after-vacation",
        ),
        pytest.param(
            [(8, 0, 9, 0, "mail", ""), (10, 30, 11, 45, "ops", "deploy")],
            "08:00 - 09:00 mail \n10:30 - 11:45 ops deploy\n16:00 - 20:00 urlaub \n",
            id="records-before-vacation",
        ),
        pytest.param(
            [(9, 0, 12, 0, "dev", "review"), (12, 0, 16, 0, "qa", "")],
            "09:00 - 12:00 dev review\n12:00 - 16:00 qa \n16:00 - 20:00 urlaub \n",
            id="records-before-vacation-touching",
        ),
        pytest.param(
            [(11, 0, 12, 0, "meet", "1:1"), (13, 0, 16, 1, "docs", "readme")],
            "08:00 - 12:00 urlaub \n"
            "\n"
            "* So. 21.09.\n"
            "11:00 - 12:00 meet 1:1\n"
            "13:00 - 16:01 docs readme\n",
            id="vacation-would-overlap",
        ),
    ],
)
def test_tng_export_vacation(
    tmp_recess_dao: RecessDao, entries: list, expected_export: str
):
    """Ensure the TNG export handles vacations."""

    to_export: dict[dt.date, list[Record]] = {}

    tmp_recess_dao.add([Vacation(dt.date(2025, 9, 21), "0,5")])

    # Regular day without vacation
    _add(
        to_export,
        dt.date(2025, 9, 10),
        [
            (10, 0, 12, 0, "project", "First work item."),
            (14, 12, 16, 12, "project", "Did some more work"),
        ],
    )

    # Entries on the recorded vacation day
    _add(to_export, dt.date(2025, 9, 21), entries)

    expected: str = (
        "* Mi. 10.09.\n"
        "10:00 - 12:00 project First work item.\n"
        "14:12 - 16:12 project Did some more work\n"
        "\n"
        "* So. 21.09.\n"
    ) + expected_export

    target = StringIO()
    export.Exporter(target, to_export).tng(
        tmp_recess_dao, merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == expected


def test_tng_export_half_holiday_and_half_vacation(
    tmp_recess_dao: RecessDao,
):
    """On a half-day holiday, only the half-day vacation is exported."""

    to_export: dict[dt.date, list[Record]] = {}

    # Holiday added first, no entries
    holiday_first = dt.date(2025, 12, 24)
    tmp_recess_dao.add([Holiday(holiday_first, "0,5")])
    tmp_recess_dao.add([Vacation(holiday_first, "0,5")])
    _add(to_export, holiday_first, [])

    # Vacation added first, entries in the morning push the vacation to the evening
    vacation_first = dt.date(2025, 12, 31)
    tmp_recess_dao.add([Vacation(vacation_first, "0,5")])
    tmp_recess_dao.add([Holiday(vacation_first, "0,5")])
    _add(to_export, vacation_first, [(9, 0, 11, 0, "dev", "review")])

    expected: str = (
        "* Mi. 24.12.\n"
        "08:00 - 12:00 urlaub \n"
        "\n"
        "* Mi. 31.12.\n"
        "09:00 - 11:00 dev review\n"
        "16:00 - 20:00 urlaub \n"
    )

    target = StringIO()
    export.Exporter(target, to_export).tng(
        tmp_recess_dao, merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == expected


def test_tng_export_vacation_length_by_weekday(tmp_recess_dao: RecessDao):
    """The length of a vacation matches the expected hours."""

    friday = dt.date(2025, 9, 26)
    tmp_recess_dao.add([Vacation(friday, "0,5")])
    expected_hours: dict[str, float] = {**EXPECTED_HOURS, "Friday": 6.0}

    target = StringIO()
    export.Exporter(target, {friday: []}).tng(
        tmp_recess_dao, merge=None, expected_hours=expected_hours
    )
    assert target.getvalue() == "* Fr. 26.09.\n08:00 - 11:00 urlaub \n"


def test_tng_export_holiday_without_vacation(
    tmp_recess_dao: RecessDao,
):
    """Holidays are not exported, regardless of whether they are half-day or not."""

    to_export: dict[dt.date, list[Record]] = {}

    full_holiday = dt.date(2025, 12, 25)
    tmp_recess_dao.add([Holiday(full_holiday, "1")])
    _add(to_export, full_holiday, [(10, 0, 12, 0, "dev", "")])

    half_holiday = dt.date(2025, 12, 26)
    tmp_recess_dao.add([Holiday(half_holiday, "0,5")])
    _add(to_export, half_holiday, [])

    target = StringIO()
    export.Exporter(target, to_export).tng(
        tmp_recess_dao, merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == "* Do. 25.12.\n10:00 - 12:00 dev \n"


def test_tng_export_merge_none_and_squash(recess_dao_mock):
    """Ensure the TNG export merges (only) if requested."""

    to_export: dict[dt.date, list[Record]] = {}

    _add(
        to_export,
        dt.date(2025, 9, 30),
        [
            (10, 0, 12, 0, "project", "First work item."),
            (14, 12, 16, 12, "project", "Did some more work"),  # Apart
            (16, 12, 16, 15, "", ""),  # splitter
            (16, 15, 16, 30, "project", ""),  # Mergeable, but apart
        ],
    )
    _add(
        to_export,
        dt.date(2025, 10, 1),
        [
            (9, 0, 11, 0, "research-1-x", "Started on the research"),
            (11, 0, 13, 0, "social", "Meeting mit wünderbärem Kollegen"),
            (14, 1, 15, 2, "project", "Work item A"),
            (15, 2, 16, 3, "project", "Work item B"),
            (16, 3, 17, 4, "project", "Work item A"),  # Same message as before
            (17, 4, 18, 5, "project", "Work item B – additional info"),  # Same prefix
            (18, 6, 18, 15, "project", "Work item B – additional info"),  # 1 min gap
            (18, 15, 18, 30, "project", ""),  # no message
        ],
    )
    _add(
        to_export,
        dt.date(2025, 10, 2),
        [
            (10, 0, 12, 0, "project", "Work item A"),
            (12, 0, 13, 0, "different", "Work item A"),  # Different project
        ],
    )

    unmerged: str = (
        "* Di. 30.09.\n"
        "10:00 - 12:00 project First work item.\n"
        "14:12 - 16:12 project Did some more work\n"
        "16:12 - 16:15  \n"
        "16:15 - 16:30 project \n"
        "\n"
        "* Mi. 01.10.\n"
        "09:00 - 11:00 research-1-x Started on the research\n"
        "11:00 - 13:00 social Meeting mit wünderbärem Kollegen\n"
        "14:01 - 15:02 project Work item A\n"
        "15:02 - 16:03 project Work item B\n"
        "16:03 - 17:04 project Work item A\n"
        "17:04 - 18:05 project Work item B - additional info\n"
        "18:06 - 18:15 project Work item B - additional info\n"
        "18:15 - 18:30 project \n"
        "\n"
        "* Do. 02.10.\n"
        "10:00 - 12:00 project Work item A\n"
        "12:00 - 13:00 different Work item A\n"
        ""
    )

    # DON'T merge
    target = StringIO()
    export.Exporter(target, to_export).tng(
        recess_dao_mock, merge=None, expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == unmerged

    # MERGE

    merged: str = (
        "* Di. 30.09.\n"
        "10:00 - 12:00 project First work item.\n"
        "14:12 - 16:12 project Did some more work\n"
        "16:12 - 16:15  \n"
        "16:15 - 16:30 project \n"
        "\n"
        "* Mi. 01.10.\n"
        "09:00 - 11:00 research-1-x Started on the research\n"
        "11:00 - 13:00 social Meeting mit wünderbärem Kollegen\n"
        "14:01 - 18:05 project Work item A; Work item B; Work item B - additional info\n"
        "18:06 - 18:30 project Work item B - additional info\n"
        "\n"
        "* Do. 02.10.\n"
        "10:00 - 12:00 project Work item A\n"
        "12:00 - 13:00 different Work item A\n"
        ""
    )

    target = StringIO()
    export.Exporter(target, to_export).tng(
        recess_dao_mock, merge="squash", expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == merged


def test_tng_export_merge_reduce(recess_dao_mock):
    """Test the output of the "reduce" strategy."""

    to_export: dict[dt.date, list[Record]] = {}

    _add(
        to_export,
        dt.date(2025, 10, 24),
        [
            (10, 0, 12, 0, "tng", "Big Techday 25"),
            (13, 00, 17, 00, "tng", "Big Techday 25"),  # Apart
        ],
    )
    _add(
        to_export,
        dt.date(2025, 10, 27),
        [
            (9, 0, 9, 15, "project", ""),  # Empty message
            (9, 15, 10, 0, "project", "#123 (First Work)"),
            (10, 0, 11, 0, "project", "#345 (Other Work)"),  # Other message
            (11, 0, 11, 57, "project", "#123 (First Work)"),  # Same message, but apart
            (11, 57, 12, 0, "project", "Nachrichten"),  # < 15 min, separate message
            (13, 0, 14, 0, "project", "#123 (First Work)"),
            (14, 0, 14, 14, "project", ""),  # < 15 min, no message
            (14, 14, 14, 30, "project", "#123 (First Work)"),  # Same message
            (14, 30, 15, 30, "project", "#345 (Other Work)"),
            (15, 30, 15, 45, "tng", "Internal"),  # Other project
            (15, 45, 16, 00, "project", "#345 (Other Work)"),  # Resume the work item
            (16, 0, 16, 15, "project", ""),
        ],
    )
    _add(
        to_export,
        dt.date(2025, 10, 28),
        [
            (10, 0, 11, 0, "project", "Work item A"),
            (11, 0, 11, 15, "project", ""),  # Only mergeable with one neighbor
            (11, 15, 12, 0, "project", "Work item B"),
            (13, 15, 14, 0, "project", "Work item A"),
            (14, 0, 15, 0, "different", "Work item A"),  # Different project
        ],
    )

    # MERGE – reduce

    reduced: str = (
        "* Fr. 24.10.\n"
        "10:00 - 12:00 tng Big Techday 25\n"
        "13:00 - 17:00 tng Big Techday 25\n"
        "\n"
        "* Mo. 27.10.\n"
        "09:00 - 10:00 project #123 (First Work)\n"
        "10:00 - 11:00 project #345 (Other Work)\n"
        "11:00 - 11:57 project #123 (First Work)\n"
        "11:57 - 12:00 project Nachrichten\n"
        "13:00 - 14:30 project #123 (First Work)\n"
        "14:30 - 15:30 project #345 (Other Work)\n"
        "15:30 - 15:45 tng Internal\n"
        "15:45 - 16:15 project #345 (Other Work)\n"
        "\n"
        "* Di. 28.10.\n"
        "10:00 - 11:15 project Work item A\n"
        "11:15 - 12:00 project Work item B\n"
        "13:15 - 14:00 project Work item A\n"
        "14:00 - 15:00 different Work item A\n"
        ""
    )

    target = StringIO()
    export.Exporter(target, to_export).tng(
        recess_dao_mock, merge="reduce", expected_hours=EXPECTED_HOURS
    )
    assert target.getvalue() == reduced


def _add(
    to_export: dict[dt.date, list[Record]],
    date: dt.date,
    entries: list[tuple[int, int, int, int, str, str]],
):
    """Short-form adding of entries on a date to the given export dict."""
    to_export[date] = [
        Record(
            dt.datetime.combine(date, dt.time(start_h, start_m)),
            dt.datetime.combine(date, dt.time(end_h, end_m)),
            cat,
            msg,
        )
        for (start_h, start_m, end_h, end_m, cat, msg) in entries
    ]


# Lower level functions #


def test_merge_entries():
    """Regression tests for TngPreprocessor.merge_entries()"""

    testee = export.TngPreprocessor.merge_entries
    strategies: list[export.MergeStrategy] = ["squash", "reduce"]

    # Corner cases – no changes

    # Empty list
    # pylint: disable-msg=use-implicit-booleaness-not-comparison
    assert testee([], strategy=None) == []

    # Single element
    ts_1 = dt.datetime(2025, 3, 21, 18, 9)
    ts_2 = dt.datetime(2025, 3, 21, 18, 34)
    c, m = "c", "m"
    single = Record(ts_1, ts_2, c, m)
    assert testee([single], strategy="squash") == [single]

    # Same message -> join
    ts_3 = dt.datetime(2025, 3, 21, 18, 49)
    mingle = Record(ts_2, ts_3, c, m)
    merged: Record = Record(single.start, mingle.end, c, m)
    for strategy in strategies:
        assert testee([single, mingle], strategy=strategy) == [merged]

    # Same category & different message, but do not touch
    jingle = Record(ts_3, dt.datetime(2025, 3, 21, 19, 3), c, "other message")
    for strategy in strategies:
        assert testee([single, jingle], strategy=strategy) == [single, jingle]

    # Corner cases – changes

    mingle.message = "different"
    merged.message = "m; different"
    assert testee([single, mingle], strategy="squash") == [merged]
    assert testee([single, mingle], strategy="reduce") == [single, mingle]

    # Regular case

    ts_4, ts_5, ts_6, ts_7, ts_8, ts_9, ts_10 = [
        ts_3 + dt.timedelta(minutes=x) for x in [15, 30, 59, 93, 103, 109, 112]
    ]
    long_list: list[Record] = [
        Record(ts_1, ts_2, c, "1"),
        Record(ts_2, ts_3, c, "2"),
        Record(ts_3, ts_4, c, "1"),  # same message -> deduplicated
        Record(ts_4, ts_5, "other", "3"),  # different category
        Record(ts_5, ts_6, c, "4"),
        Record(ts_7, ts_8, c),  # does not touch previous; empty message is ignored
        Record(ts_8, ts_9, c, "5"),
        Record(ts_9, ts_10, c, "6"),
    ]
    squashed = testee(long_list, strategy="squash")
    assert squashed == [
        Record(ts_1, ts_4, c, "1; 2"),
        Record(ts_4, ts_5, "other", "3"),
        Record(ts_5, ts_6, c, "4"),
        Record(ts_7, ts_10, c, "5; 6"),
    ]
    reduced = testee(long_list, strategy="reduce")
    assert reduced == long_list[0:5] + [
        Record(ts_7, ts_9, c, "5"),
        Record(ts_9, ts_10, c, "6"),
    ]

    # Non-functional condition: Should not modify the passed-in list or its elements

    first, second = Record(ts_1, ts_2, c, "1"), Record(ts_1, ts_2, c, "2")
    first_copy, second_copy = Record.from_other(first), Record.from_other(second)
    mergeable = [first, second]
    testee(mergeable, strategy="squash")
    assert mergeable == [first_copy, second_copy]
