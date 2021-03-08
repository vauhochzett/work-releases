#!/usr/bin/env python3

""" Utils for the work module. """

import datetime as dt
from collections import Counter
from typing import List, Optional


def verify_date_arguments(
    year: Optional[int], month: Optional[int] = None, day: Optional[int] = None
):
    """ Ensure only the allowed combinations are set and all values are valid. """

    if year is None and month is None and day is None:
        return

    if year is None or (month is None and day is not None):
        raise TypeError("Invalid combination of year, month and day")

    month = month or 1
    day = day or 1
    # datetime verifies the validity of the given date
    dt.datetime(year, month, day)


def minutes_difference(start: dt.datetime, end: dt.datetime) -> float:
    """ Calculates the minutes between start and end time. If end < start the result is negative! """
    return (end - start) / dt.timedelta(minutes=1)


class PrinTable:
    def __init__(self) -> None:
        self.rows: List[List[str]] = []
        self.col_widths: Counter = Counter()

    def add_row(self, row: List[str]) -> None:
        self.rows.append(row)
        for i, col in enumerate(row):
            self.col_widths[i] = max(self.col_widths[i], len(col))

    def printable(self) -> List[List[str]]:
        """ Return rows with each cell left-justified to match the column width. """
        result: List[List[str]] = []
        for row in self.rows:
            result.append([])
            for i, col in enumerate(row):
                result[-1].append(col.ljust(self.col_widths[i]))
        return result
