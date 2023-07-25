#!/usr/bin/env python3
"""Shared util functions"""

# pylint: disable=missing-function-docstring, invalid-name

import datetime as dt
import pathlib
from types import SimpleNamespace

import pytest  # pylint: disable-msg=import-error

from work_components.dao.core import WorkDao

## Fixtures ##


@pytest.fixture(name="tmp_work_dao")
def fixture_tmp_work_dao(tmp_path: pathlib.Path):
    return WorkDao(tmp_path)


## Methods ##


def get_time_HHMM(time_string) -> dt.time:
    return dt.datetime.strptime(time_string, "%H:%M").time()


def get_datetime_HHMM(time_string) -> dt.datetime:
    return dt.datetime.combine(dt.date.today(), get_time_HHMM(time_string))


def get_datetime_HHMM_DDMMYYYY(time_str, date_str, year_str=None) -> dt.datetime:
    if year_str is None:
        year_str = str(dt.date.today().year)
    return dt.datetime.strptime(
        "{} {}{}".format(time_str, date_str, year_str), "%H:%M %d.%m.%Y"
    )


def get_date_DD(date_string: str) -> dt.date:
    return get_date_DDMM("{}{}.".format(date_string, dt.date.today().month))


def get_date_DDMM(date_string: str) -> dt.date:
    return get_date_DDMMYYYY("{}{}".format(date_string, dt.date.today().year))


def get_date_DDMMYYYY(date_string: str) -> dt.date:
    return dt.datetime.strptime(date_string, "%d.%m.%Y").date()


def times_are_equal(baseline_tm: dt.time, result_tm: dt.time):
    def mkdt(t):
        return dt.datetime.combine(dt.date.today(), t)

    return datetimes_are_equal(mkdt(baseline_tm), mkdt(result_tm))


def datetimes_are_equal(baseline_dt: dt.datetime, result_dt: dt.datetime):
    return 30 > abs((baseline_dt - result_dt).total_seconds())


def bare_args():
    return SimpleNamespace(debug=True, dry_run=False)
