#!/usr/bin/env python3
# encoding=utf-8

""" The DAO for the work module. """

import datetime as dt
from typing import Optional, List, Tuple

from dao.consts import TIME_FORMAT


def _parse_protocol_row(entry: List[str]) -> Tuple[dt.datetime, dt.datetime]:
	""" Parse one row of a protocol file in the form of ["start", "end"]. """

	if len(entry) != 2:
		raise ValueError("Number of entries in protocol line does not match the expected number of 2")

	start, end = entry
	fmt = lambda x: dt.datetime.strptime(x, TIME_FORMAT)
	return (fmt(start), fmt(end))


def _verify_date_arguments(year:Optional[int], month:Optional[int] = None, day:Optional[int] = None):
	""" Ensure only the allowed combinations are set and all values are valid. """

	if year is None and month is None and day is None:
		return

	if (year is None
		or (month is None and day is not None)):
		raise RuntimeError("Invalid combination of year, month and day")

	month = month or 1
	day = day or 1
	# datetime verifies the validity of the given date
	dt.datetime(year, month, day)
