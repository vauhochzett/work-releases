#!/usr/bin/env python3

"""The DAO for the recess files."""

import datetime as dt
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Literal, TypeGuard, cast, get_args

from work.components.consts import RECESS_DIRECTORY_NAME, RECESS_FILE_EXTENSION

# Each recess file is a JSON dictionary with three elements:
# holidays          = {}  --  a dictionary of holidays (value: factor)
# reduced_hour_days = {}  --  a dictionary of reduced hour days (value: reduced hour value)
# vacations         = {}  --  a dictionary of vacation days (value: factor)
#
# For example:
# {
#   "holidays" : {
#     "2021-01-05": "1",
#     "2021-12-24": "0,5"
#   },
#   "reduced_hour_days" : {
#     "2021-01-05": 4.0
#   },
#   "vacations" : {
#     "2025-09-03": "1",
#     "2025-09-16": "0,5"
#   }
# }
#
# Each list needs to be unique. A day may only be in multiple lists if it is a
# half-day holiday combined with a half-day vacation (see `may_share_date()`).


# TODO:
# 1.) Prevent duplicates (or handle smartly)
# 2.) Rename directory?

DATE_FORMAT: str = "%Y-%m-%d"
Factor = Literal["1", "0,5"]
FACTORS: tuple[Factor, ...] = get_args(Factor)


def is_factor(value: str) -> TypeGuard[Factor]:
    """Return if the given value is a valid factor. Narrows its type to `Factor`."""
    return value in FACTORS


@dataclass
class Recess:
    """A generic recess day."""

    date: dt.date

    def __init__(self, date: dt.date):
        self.date = date

    def __str__(self) -> str:
        return self.date.strftime(DATE_FORMAT)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Recess):
            return False
        return other.date == self.date

    def __lt__(self, other) -> bool:
        return self.date < other.date


@dataclass
class Factorized:
    """A mixin to mark recess that can span both a full or a half day."""

    factor: Factor

    @property
    def half_day(self) -> bool:
        """Return if the recess is only for a half day."""
        return {"0,5": True, "1": False}[self.factor]

    def length(self, normal_length: dt.timedelta) -> dt.timedelta:
        """Return the length of the free block, relative to a regular work day."""
        return normal_length * 0.5 if self.half_day else normal_length


@dataclass
class Holiday(Factorized, Recess):
    """A public holiday."""


@dataclass
class Vacation(Factorized, Recess):
    """A vacation, representing paid-time-off."""


@dataclass
class ReducedHourDay(Recess):
    """A reduced day, denoting a day where less hours need to be worked."""

    hours: float = 0

    def __init__(self, date: dt.date, hours: float):
        super().__init__(date=date)
        self.hours = hours


class ExistsError(Exception):
    """Exception that denotes that a recess day exists already."""


def may_share_date(first: Recess, second: Recess) -> bool:
    """Return if the two recess days may be stored on the same date."""
    # Only a half-day holiday and a half-day vacation can be combined.
    return (
        {type(first), type(second)} == {Holiday, Vacation}
        and cast(Factorized, first).half_day
        and cast(Factorized, second).half_day
    )


class RecessFile:
    """Writes to file on update. Creates directory and file if nonexistent."""

    holidays_k: str = "holidays"
    reduceds_k: str = "reduced_hour_days"
    vacations_k: str = "vacations"

    # work_directory (see work.components.consts)
    # |- recess/
    #    |- 2020.wvac
    #    |- 2021.wvac
    def __init__(self, recess_directory: Path, year: int) -> None:
        self.recess_directory = recess_directory
        self.file: Path = Path(recess_directory, f"{year}.{RECESS_FILE_EXTENSION}")
        self._containers: dict[type[Recess], list] = {
            Holiday: [],
            ReducedHourDay: [],
            Vacation: [],
        }
        if not self.file.exists():
            return

        with self.file.open(mode="r", encoding="utf-8") as v_file:
            try:
                vf_json = json.load(v_file)
            except Exception as exc:
                raise OSError(f"Invalid free days file {self.file}: {exc}") from exc

        # We intentionally do not check for an erroneous file here,
        # as this should not be edited by the user.

        # <MIGRATE-holidays> To be removed in v1.4 #
        self.holidays.extend(
            Holiday(date=holi_day, factor=factor)
            for holi_day, factor in RecessFile._parse_factorized(
                vf_json[RecessFile.holidays_k]
            )
        )
        self.reduced_hour_days.extend(
            ReducedHourDay(
                date=dt.datetime.strptime(redu_day, DATE_FORMAT).date(), hours=hours
            )
            for redu_day, hours in vf_json[RecessFile.reduceds_k].items()
        )

        # <MIGRATE-vacations> To be removed in v1.4 #
        self.vacations.extend(
            Vacation(date=vaca_day, factor=factor)
            for vaca_day, factor in RecessFile._parse_factorized(
                vf_json[RecessFile.vacations_k]
            )
        )

    @property
    def holidays(self) -> list[Holiday]:
        """The stored holidays."""
        return self._containers[Holiday]

    @property
    def reduced_hour_days(self) -> list[ReducedHourDay]:
        """The stored reduced hour days."""
        return self._containers[ReducedHourDay]

    @property
    def vacations(self) -> list[Vacation]:
        """The stored vacations."""
        return self._containers[Vacation]

    @staticmethod
    def _parse_factorized(stored: list | dict) -> list[tuple[dt.date, Factor]]:
        """
        Parse a dictionary of days with factors.

        <MIGRATE-free-days> To be removed in v1.4:
        Temporarily also accepts the old recess format (a list of days).
        """
        try:
            parsed = list(stored.items())  # type: ignore[union-attr]
        except AttributeError:
            parsed = [(d, "1") for d in stored]
        assert all(is_factor(f) for (_, f) in parsed)
        return [
            (dt.datetime.strptime(d, DATE_FORMAT).date(), cast(Factor, f))
            for (d, f) in parsed
        ]

    @property
    def recess(self) -> Iterable[Recess]:
        """Iterate over stored recess containers of any type."""
        yield from chain(self.holidays, self.reduced_hour_days, self.vacations)

    def recess_on(self, date: dt.date) -> list[Recess]:
        """Get all stored recess containers of any type for a given date."""
        return [rec for rec in self.recess if rec.date == date]

    def _container(self, of: Recess) -> list:
        """Return the container storing recess days matching the given instance."""
        return self._containers[type(of)]

    def add_any(self, add_us: Sequence[Recess]):
        """Add any type of recess day."""
        overlap: list[dt.date] = []
        for adding in add_us:
            on_date: list[Recess] = self.recess_on(adding.date)
            if not on_date:
                continue
            if len(on_date) == 1 and may_share_date(on_date[0], adding):
                continue
            overlap.append(adding.date)

        if overlap:
            raise ExistsError(
                "Free day(s) already stored: "
                f"{', '.join([o_date.strftime('%d.%m.%Y') for o_date in overlap])}"
            )
        for add_me in add_us:
            self._container(add_me).append(add_me)
        self._write_out()

    def remove_any(self, remove_us: Sequence[Recess]):
        """Remove any type of recess day."""
        missing = [rec for rec in remove_us if rec not in self._container(rec)]
        if missing:
            raise ValueError(f"Free day(s) not stored: {', '.join(map(repr, missing))}")

        for remove_me in remove_us:
            self._container(remove_me).remove(remove_me)
        self._write_out()

    def _write_out(self):
        """Write cached days to file. Creates directory and file if nonexistent."""

        # Create recess directory if it does not exist.
        self.recess_directory.mkdir(exist_ok=True)

        out_dict = {
            RecessFile.holidays_k: {str(h): h.factor for h in sorted(self.holidays)},
            RecessFile.reduceds_k: {
                str(rhd): rhd.hours for rhd in sorted(self.reduced_hour_days)
            },
            RecessFile.vacations_k: {str(v): v.factor for v in sorted(self.vacations)},
        }

        with self.file.open(mode="w", encoding="utf-8", newline="\n") as v_file:
            json.dump(out_dict, v_file, indent="\t", ensure_ascii=False)


class RecessDao:
    """Interface to manage recess. Handles `RecessFile`s internally."""

    def __init__(self, work_directory: Path) -> None:
        self.directory: Path = work_directory.joinpath(RECESS_DIRECTORY_NAME)
        self.recess_files: dict[int, RecessFile] = {}

    def _get(self, year: int) -> RecessFile:
        """Load RecessFile from cache. If not cached, load from disk."""
        if year not in self.recess_files:
            self.recess_files[year] = RecessFile(self.directory, year)
        return self.recess_files[year]

    def get_holidays(self, year: int) -> list[Holiday]:
        """Return stored holidays in the given year."""
        return self._get(year=year).holidays

    def get_reduced_hour_days(self, year: int) -> list[ReducedHourDay]:
        """Return stored reduced days in the given year."""
        return self._get(year=year).reduced_hour_days

    def get_vacations(self, year: int) -> list[Vacation]:
        """Return stored vacations in the given year."""
        # TODO: We could return these as ranges of continuous days
        return self._get(year=year).vacations

    def has_days(self, year: int) -> bool:
        """Return if the given year has any recess days."""
        r_file: RecessFile = self._get(year=year)
        return (
            len(r_file.holidays) > 0
            or len(r_file.reduced_hour_days) > 0
            or len(r_file.vacations) > 0
        )

    def add(self, recesses: Sequence[Recess]) -> None:
        """Add the given recess days. Raises if any of them overlaps a stored one."""
        for year, add_us in self._by_year(recesses).items():
            self._get(year=year).add_any(add_us)

    def remove(self, recesses: Sequence[Recess]) -> None:
        """Remove the given recess days. Raises if any of them is not stored."""
        for year, remove_us in self._by_year(recesses).items():
            self._get(year=year).remove_any(remove_us)

    @staticmethod
    def _by_year(recesses: Sequence[Recess]) -> dict[int, list[Recess]]:
        """Group the given recess days by year."""
        recesses_by_year: defaultdict[int, list[Recess]] = defaultdict(list)
        for rec in recesses:
            recesses_by_year[rec.date.year].append(rec)
        return recesses_by_year

    def get_recesses_for(self, date: dt.date) -> list[Recess]:
        """Return the associated recess days for the given date."""
        return self._get(year=date.year).recess_on(date)

    def length_after_reduction(
        self, date: dt.date, normal_length: dt.timedelta
    ) -> dt.timedelta:
        """
        Get the reduced work length for a given date.

        If the day is not a (partially) free day, `normal_length` is returned.
        """
        associated_recess: list[Recess] = self.get_recesses_for(date)
        if not associated_recess:
            return normal_length

        # A reduced hour day can never share its date.
        if isinstance(associated_recess[0], ReducedHourDay):
            assert len(associated_recess) == 1
            return dt.timedelta(hours=associated_recess[0].hours)

        # Holidays and vacations may share their date, so we can have one or two.
        assert all(isinstance(a, Factorized) for a in associated_recess)
        reduction: dt.timedelta = sum(
            (cast(Factorized, rec).length(normal_length) for rec in associated_recess),
            start=dt.timedelta(),
        )
        return normal_length - reduction
