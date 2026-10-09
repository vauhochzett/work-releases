#!/usr/bin/env python3
"""Smart date/time parsing"""

import datetime as dt
import re
from enum import Enum
from typing import Literal

from work.components import util
from work.components.dao.rc import RC
from work.components.timestamps import Timestamp


class RoundingMode(Enum):
    """How to round the time."""

    NONE = 0
    DOWN = 1
    UP = 2


# time resolution and parsing #


def resolve_time_argument(
    argument: str, baseline_date: dt.date, rounding_mode: RoundingMode
) -> dt.datetime:
    """Parse the input to the time argument.

    Important: This function only understands mode-agnostic times."""

    # Custom Rounding: now-, now+, now! (now-/+ always runds down/up; now! does not round)
    if argument.startswith("now"):
        baseline_time = dt.datetime.now().replace(second=0, microsecond=0).time()
        baseline_datetime = dt.datetime.combine(baseline_date, baseline_time)

        valid_arguments = [f"now{suffix}" for suffix in ["", "+", "-", "!"]]
        if argument not in valid_arguments:
            raise ValueError(
                f'Invalid argument "{argument}". Valid options: {", ".join(valid_arguments)}'
            )

        if argument == "now-":
            rounding_mode = RoundingMode.DOWN
        elif argument == "now+":
            rounding_mode = RoundingMode.UP
        elif argument == "now!":
            rounding_mode = RoundingMode.NONE

        return round_time(baseline_datetime, rounding_mode)

    parsed_time: Timestamp = parse_time_str(argument)
    return parsed_time.combined(baseline_date)


def round_time(
    baseline_datetime: dt.datetime, rounding_mode: RoundingMode
) -> dt.datetime:
    """
    Round the given baseline_datetime based on the given rounding_mode.

    Keyword arguments:
    - baseline_time : The baseline (datetime object)
    - mode          : start (down) or stop (up)
    """

    buckets = RC().rounding_precision
    assert buckets in range(1, 61)  # Must be in 1–60

    modulo_min = baseline_datetime.minute % buckets

    # Time is already rounded / no rounding specified
    if modulo_min == 0 or rounding_mode == RoundingMode.NONE:
        return baseline_datetime

    offset = dt.timedelta(minutes=-modulo_min)

    # We have currently rounded down; to round up, add exactly one bucket
    if rounding_mode == RoundingMode.UP:
        offset += dt.timedelta(minutes=buckets)

    return baseline_datetime + offset


def parse_time_str(argument: str) -> Timestamp:
    """
    Return the time corresponding to the given string.
    Possible inputs:
    - 1:1 / 12:30 / 15:9 (%H:%M)
    - 2 / 19 / 23 (%H)
    """

    if re.fullmatch(r"\d{1,2}", argument):
        argument += ":00"

    if re.fullmatch(r"\d{4}", argument):
        argument = f"{argument[0:2]}:{argument[2:4]}"

    match = re.fullmatch(r"(\d{1,2}):(\d{1,2})", argument)

    if not match:
        raise ValueError('Invalid time string "' + argument + '" given; see --help')

    hour = int(match.group(1))
    minute = int(match.group(2))

    return Timestamp(hour=hour, minute=minute)


def parse_time_period_str(argument: str) -> tuple[int, int]:
    """Return the hours and minutes of a period denoted as H:M."""
    time: Timestamp = parse_time_str(argument)
    return time.hour, time.minute


# date resolution and parsing #


def resolve_day_argument(argument: str) -> dt.date:
    """Parse the input to the day argument. Accepts dates and day names."""

    if not argument:
        raise ValueError("Empty day argument is not parseable.")

    try:
        return parse_date_str(argument)
    except ValueError:
        # Not parseable as date, so it must be a day name.
        pass

    yesterday: dt.date = dt.date.today() - dt.timedelta(days=1)
    last_seven_days: list[dt.date] = util.get_period(
        period_start=yesterday - dt.timedelta(days=6), period_end=yesterday
    )
    # Double-check that we have selected a full week
    assert sorted([d.weekday() for d in last_seven_days]) == list(range(7))

    today_yesterday: list[tuple[str, dt.date]] = [
        ("today", dt.date.today()),
        ("yesterday", dt.date.today() - dt.timedelta(days=1)),
    ]

    day_list: list[tuple[str, dt.date]] = today_yesterday + [
        (day.strftime("%A").casefold(), day) for day in last_seven_days
    ]

    match: tuple[str, dt.date] | None = None
    argument = argument.casefold()
    for day_name, day in day_list:
        # Full match – names are unique
        if argument == day_name:
            return day

        # No match
        if not day_name.startswith(argument):
            continue

        # Partial match: only accept if unambiguous
        if match is not None:
            raise ValueError(
                f'Argument "{argument}" is ambiguous, as it matches at least two '
                f'options: "{match[0]}" and "{day_name}"'
            )
        match = (day_name, day)

    if match is None:
        raise ValueError(f'Argument "{argument}" does not match any day of the week')
    return match[1]


def parse_date_str(argument: str) -> dt.date:
    """
    Return the date corresponding to the given string.
    Possible inputs:
    - 12. (%d.)
    - 1.1. / 12.02. (%d.%m.)
    - 25.2.19 / 9.9.2020 (%d.%m.%y)

    When no year is given, the current year is assumed.
    """

    # Match groups: 1 = day, 2 = month + year, 3 = month, 4 = year
    date_pattern = r"(\d{1,2})\.((\d{1,2})\.(\d{2}|\d{4})?)?"

    match = re.fullmatch(date_pattern, argument)
    if not match:
        raise ValueError(f'The date string "{argument}" can\'t be parsed; see --help.')

    day = int(match.group(1))

    # The month and year might not be given; in that case we use the current one
    today = dt.date.today()

    given_month: str | None = match.group(3)
    month = int(given_month) if given_month is not None else today.month
    given_year: str | None = match.group(4)
    year: int = today.year
    if given_year is not None:
        if len(given_year) == 2:
            given_year = f"20{given_year}"
        year = int(given_year)

    return dt.date(year=year, month=month, day=day)


def resolve_month_argument(argument: str | Literal[-1]) -> dt.date:
    """
    Parse the input to the month argument. The day of the returned date is arbitrary.

    Possible inputs:
    - `None` -> returns the current month
    - 1, 05         (%m)
    - 12/24, 9/2019 (%m/%y)
    """

    today: dt.date = dt.date.today()

    if argument == -1:
        return today

    arg_pattern: str = r"(?P<month>\d{1,2})(/(?P<year>\d{2}(?:\d{2})?))?"
    if (match := re.fullmatch(arg_pattern, argument)) is None:
        raise ValueError(f'The month string "{argument}" can\'t be parsed; see --help.')

    year: str = match.groupdict(default=f"{today.year}")["year"]
    if len(year) == 2:
        year = f"20{year}"

    return dt.datetime.strptime(f"{match.group('month'):0>2}/{year}", "%m/%Y").date()
