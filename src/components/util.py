#!/usr/bin/env python3
# encoding=utf-8

""" Utils for the work module. """

import datetime as dt
from typing import Optional, List, Tuple

from components.consts import TIME_FORMAT


def verify_date_arguments(year:Optional[int], month:Optional[int] = None, day:Optional[int] = None):
	""" Ensure only the allowed combinations are set and all values are valid. """

	if year is None and month is None and day is None:
		return

	if (year is None
		or (month is None and day is not None)):
		raise TypeError("Invalid combination of year, month and day")

	month = month or 1
	day = day or 1
	# datetime verifies the validity of the given date
	dt.datetime(year, month, day)


def minutes_difference(start:dt.datetime, end:dt.datetime) -> float:
	""" Calculates the minutes between start and end time. If end < start the result is negative! """
	return (end - start) / dt.timedelta(minutes=1)
