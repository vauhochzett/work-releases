#!/usr/bin/env python3
"""Unit tests for recess_dao"""

import datetime as dt
import pathlib
import random
from collections import defaultdict

import pytest  # pylint: disable-msg=import-error

from work.components.dao.recess import (
    ExistsError,
    Holiday,
    Recess,
    RecessDao,
    ReducedHourDay,
    Vacation,
)


@pytest.fixture
def tmp_recess_dao(tmp_path: pathlib.Path):
    return RecessDao(tmp_path)


def test_recess_class():
    """Regression tests for the `Recess` container."""

    # __str__
    a_date = dt.date(2021, 8, 10)
    r = Recess(a_date)
    assert "2021-08-10" == str(r)

    # __eq__
    h = Holiday(a_date, "1")
    v = Vacation(a_date, factor="1")
    assert r == h and r == v

    # __lt__
    second_date: dt.date = a_date - dt.timedelta(days=1)
    r_2 = Recess(second_date)
    assert r_2 < r

    # ReducedHourDay
    rhd = ReducedHourDay(a_date, 9000)
    assert 9000 == rhd.hours


def _assert_dao_is_empty(recess_dao: RecessDao):
    for year in range(2000, 2100):
        assert [] == recess_dao.get_holidays(year)
        assert [] == recess_dao.get_reduced_hour_days(year)
        assert [] == recess_dao.get_vacations(year)
        assert not recess_dao.has_days(year)


def test_recess_dao(tmp_recess_dao: RecessDao):
    """Regression tests for the `RecessDao` interface."""

    # Empty at the start
    _assert_dao_is_empty(tmp_recess_dao)

    # Normal minutes if date not set
    any_date = dt.date(
        random.randint(2000, 2050), random.randint(1, 12), random.randint(1, 28)
    )
    normal = dt.timedelta(hours=random.randint(1, 8))
    assert normal == tmp_recess_dao.length_after_reduction(any_date, normal)

    # Add some days
    reduced_hour_date = dt.date(2021, 8, 10)
    reduced_hours = 4
    vacation = [dt.date(2090, 1, 15) + dt.timedelta(days=x) for x in range(4)]
    half_vacation_date = dt.date(2090, 9, 16)
    tmp_recess_dao.add([Holiday(any_date, "1")])
    tmp_recess_dao.add([ReducedHourDay(reduced_hour_date, reduced_hours)])
    tmp_recess_dao.add([Vacation(d, "1") for d in vacation])
    tmp_recess_dao.add([Vacation(half_vacation_date, "0,5")])

    # Find days again
    assert [Holiday(any_date, "1")] == tmp_recess_dao.get_holidays(any_date.year)
    assert [
        ReducedHourDay(reduced_hour_date, reduced_hours)
    ] == tmp_recess_dao.get_reduced_hour_days(reduced_hour_date.year)
    assert [Vacation(v, factor="1") for v in vacation] + [
        Vacation(half_vacation_date, factor="0,5")
    ] == tmp_recess_dao.get_vacations(vacation[0].year)
    for year in [any_date.year, reduced_hour_date.year, vacation[0].year]:
        assert tmp_recess_dao.has_days(year)

    # Get hours
    for zero_hours_date in [any_date] + vacation:
        assert dt.timedelta() == tmp_recess_dao.length_after_reduction(
            zero_hours_date, dt.timedelta(hours=4)
        )
    assert dt.timedelta(hours=reduced_hours) == tmp_recess_dao.length_after_reduction(
        reduced_hour_date, dt.timedelta(hours=10)
    )
    assert dt.timedelta(hours=4) == tmp_recess_dao.length_after_reduction(
        half_vacation_date, dt.timedelta(hours=8)
    )

    # Remove all
    tmp_recess_dao.remove(
        [
            Holiday(any_date, "1"),
            ReducedHourDay(reduced_hour_date, reduced_hours),
            Vacation(half_vacation_date, "0,5"),
        ]
        + [Vacation(v, "1") for v in vacation]
    )
    _assert_dao_is_empty(tmp_recess_dao)


def test_recess_dao_vacation_special_cases(tmp_recess_dao: RecessDao):
    """Test special cases concerning vacations, as they can vary in length and dates."""

    # Vacation covering two years
    vacation = [dt.date(2090, 12, 28) + dt.timedelta(days=x) for x in range(14)]
    tmp_recess_dao.add([Vacation(d, "1") for d in vacation])

    # The vacation covers two years, so we expect only the days of each year when we ask for a year.
    vacations_by_year: defaultdict[int, list[Vacation]] = defaultdict(list)
    for v in vacation:
        vacations_by_year[v.year].append(Vacation(v, factor="1"))
    for year, vacation_objs in vacations_by_year.items():
        assert vacation_objs == tmp_recess_dao.get_vacations(year)

    # With all half-day vacations, the expected minutes are also only halved
    tmp_recess_dao.remove([Vacation(v, factor="1") for v in vacation])
    tmp_recess_dao.add([Vacation(d, "0,5") for d in vacation])
    expected = dt.timedelta()
    for v in vacation:
        expected += tmp_recess_dao.length_after_reduction(v, dt.timedelta(hours=8))
    assert expected == len(vacation) * dt.timedelta(hours=4)


def test_recess_dao_half_holiday(tmp_recess_dao: RecessDao):
    """A half-day holiday can be combined with a half-day vacation, and nothing else."""

    date = dt.date(2090, 12, 24)
    tmp_recess_dao.add([Holiday(date, "0,5")])
    assert [Holiday(date, "0,5")] == tmp_recess_dao.get_holidays(date.year)
    assert dt.timedelta(hours=4) == tmp_recess_dao.length_after_reduction(
        date, dt.timedelta(hours=8)
    )

    # Full-day vacations and reduced hour days cannot be combined with it
    with pytest.raises(ExistsError):
        tmp_recess_dao.add([Vacation(date, "1")])
    with pytest.raises(ExistsError):
        tmp_recess_dao.add([ReducedHourDay(date, 2)])

    # A half-day vacation fills the remaining half day
    tmp_recess_dao.add([Vacation(date, "0,5")])
    assert dt.timedelta() == tmp_recess_dao.length_after_reduction(
        date, dt.timedelta(hours=8)
    )
    assert [Holiday(date, "0,5"), Vacation(date, "0,5")] == (
        tmp_recess_dao.get_recesses_for(date)
    )

    # A second half-day vacation is not allowed
    with pytest.raises(ExistsError):
        tmp_recess_dao.add([Vacation(date, "0,5")])

    # Persisted and reloaded
    reloaded = RecessDao(tmp_recess_dao.directory.parent)
    assert [Holiday(date, "0,5")] == reloaded.get_holidays(date.year)
    assert reloaded.get_holidays(date.year)[0].half_day
    assert [Vacation(date, "0,5")] == reloaded.get_vacations(date.year)

    # Only stored recess days can be removed; nothing is removed otherwise
    with pytest.raises(ValueError, match="not stored"):
        tmp_recess_dao.remove([Vacation(date, "0,5"), Vacation(date, "1")])
    assert 2 == len(tmp_recess_dao.get_recesses_for(date))

    # Removing one keeps the other
    tmp_recess_dao.remove([Vacation(date, "0,5")])
    assert [Holiday(date, "0,5")] == tmp_recess_dao.get_recesses_for(date)
    tmp_recess_dao.remove([Holiday(date, "0,5")])
    _assert_dao_is_empty(tmp_recess_dao)


def test_recess_dao_full_holiday_excludes_half_vacation(tmp_recess_dao: RecessDao):
    """A full-day holiday cannot be combined with a half-day vacation."""

    date = dt.date(2090, 12, 25)
    tmp_recess_dao.add([Holiday(date, "1")])
    with pytest.raises(ExistsError):
        tmp_recess_dao.add([Vacation(date, "0,5")])


def test_recess_file_old_holiday_format(tmp_recess_dao: RecessDao):
    """Holidays stored in the old list format are read as full-day holidays."""

    tmp_recess_dao.directory.mkdir()
    tmp_recess_dao.directory.joinpath("2090.wvac").write_text(
        '{"holidays": ["2090-01-01"], "reduced_hour_days": {}, "vacations": {}}',
        encoding="utf-8",
    )
    assert [Holiday(dt.date(2090, 1, 1), "1")] == tmp_recess_dao.get_holidays(2090)
    assert not tmp_recess_dao.get_holidays(2090)[0].half_day


def test_recess_dao_modifies_existing_file(tmp_recess_dao: RecessDao):
    """Adding and removing works on recess days loaded from an existing file."""

    date = dt.date(2090, 12, 24)
    tmp_recess_dao.add([Holiday(date, "0,5")])

    # Add via a fresh DAO, which loads the existing file
    RecessDao(tmp_recess_dao.directory.parent).add([Vacation(date, "0,5")])
    reloaded = RecessDao(tmp_recess_dao.directory.parent)
    assert [Holiday(date, "0,5"), Vacation(date, "0,5")] == (
        reloaded.get_recesses_for(date)
    )

    # Remove via a fresh DAO, which loads the existing file
    RecessDao(tmp_recess_dao.directory.parent).remove([Holiday(date, "0,5")])
    reloaded = RecessDao(tmp_recess_dao.directory.parent)
    assert [Vacation(date, "0,5")] == reloaded.get_recesses_for(date)
