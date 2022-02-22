#!/usr/bin/env python3
""" Unit tests for recess_dao """

import datetime as dt
import pathlib
import random
from collections import defaultdict
from typing import DefaultDict, List

import pytest  # pylint: disable-msg=import-error

from work_components.dao.recess import (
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
    h = Holiday(a_date)
    v = Vacation(a_date)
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

    # None if date not set
    any_date = dt.date(
        random.randint(2000, 2050), random.randint(1, 12), random.randint(1, 28)
    )
    assert None is tmp_recess_dao.reduced_hours(any_date)

    # Add some days
    reduced_hour_date = dt.date(2021, 8, 10)
    reduced_hours = 4
    vacation = [dt.date(2090, 1, 15) + dt.timedelta(days=x) for x in range(4)]
    tmp_recess_dao.add_holiday(any_date)
    tmp_recess_dao.add_reduced_hour_day(reduced_hour_date, reduced_hours)
    tmp_recess_dao.add_vacation(vacation[0], vacation[-1])

    # Find days again
    assert [Holiday(any_date)] == tmp_recess_dao.get_holidays(any_date.year)
    assert [
        ReducedHourDay(reduced_hour_date, reduced_hours)
    ] == tmp_recess_dao.get_reduced_hour_days(reduced_hour_date.year)
    assert [Vacation(v) for v in vacation] == tmp_recess_dao.get_vacations(
        vacation[0].year
    )
    for year in [any_date.year, reduced_hour_date.year, vacation[0].year]:
        assert tmp_recess_dao.has_days(year)

    # Get hours
    for zero_hours_date in [any_date] + vacation:
        assert 0 == tmp_recess_dao.reduced_hours(zero_hours_date)
    assert reduced_hours == tmp_recess_dao.reduced_hours(reduced_hour_date)

    # Remove all
    tmp_recess_dao.remove([any_date, reduced_hour_date] + vacation)
    _assert_dao_is_empty(tmp_recess_dao)


def test_recess_dao_vacation_special_cases(tmp_recess_dao: RecessDao):
    """Test special cases concerning vacations, as they can vary in length and dates."""
    # Vacation covering two years
    vacation = [dt.date(2090, 12, 28) + dt.timedelta(days=x) for x in range(14)]
    tmp_recess_dao.add_vacation(vacation[0], vacation[-1])

    # The vacation covers two years, so we expect only the days of each year when we ask for a year.
    vacations_by_year: DefaultDict[int, List[Vacation]] = defaultdict(list)
    for v in vacation:
        vacations_by_year[v.year].append(Vacation(v))
    for year, vacation_objs in vacations_by_year.items():
        assert vacation_objs == tmp_recess_dao.get_vacations(year)
