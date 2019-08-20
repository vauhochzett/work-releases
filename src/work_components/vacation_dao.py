#!/usr/bin/env python3

""" The DAO for the vacation files. """

import datetime as dt
from pathlib import Path
from typing import Iterator, List

from work_components.consts import (
    VACATION_DIRECTORY_NAME,
    VACATION_FILE_EXTENSION,
)

VACATION_DATE_FORMAT:str = "%Y-%m-%d\n"

# Each vacation file is a simple list of dates, each date standing for one vacation day.
# For example:
# 2021-01-03
# 2021-01-05

class VacationFile:
    """ Writes to file on update. Creates vacations directory and vacation file, if nonexistent. """

    # work_directory (see work_components/consts.py)
    # |- vacations/
    #    |- 2020.wvac
    #    |- 2021.wvac
    def __init__(self, work_directory: str, year: int) -> None:
        self.directory: Path = Path(
            work_directory,
            VACATION_DIRECTORY_NAME
        )
        self.file: Path = Path(
            self.directory,
            f"{year}.{VACATION_FILE_EXTENSION}"
        )
        self.lines: List[str] = []
        if self.file.exists():
            with self.file.open(mode="r") as vf:
                self.lines = vf.readlines()

    def add(self, date: dt.date) -> None:
        self.lines.append(date.strftime(VACATION_DATE_FORMAT))
        self._write_out()

    def remove(self, date: dt.date) -> None:
        try:
            self.lines.remove(date.strftime(VACATION_DATE_FORMAT))
            self._write_out()
        except ValueError:
            raise ValueError("Vacation day could not be removed, as it does not exist.")

    def _write_out(self):
        """ Write cached days to file. Creates directory and file if nonexistent. """

        # Create vacations directory if it does not exist.
        self.directory.mkdir(exist_ok=True)

        self.lines.sort()
        with self.file.open(mode="w") as vf:
            vf.writelines(self.lines)

    def get_days(self) -> Iterator[str]:
        return map(lambda l: l[:-1], self.lines)

    def contains(self, day: dt.date) -> bool:
        return day.strftime(VACATION_DATE_FORMAT) in self.lines
