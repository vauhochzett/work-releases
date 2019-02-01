#!/usr/bin/env python3
# encoding=utf-8

""" The work time protocol app tracks working hours in an interaction model similar to git. """

import sys
assert sys.version_info >= (3, 6)

import argparse
import csv
import datetime as dt
from enum import Enum
import hashlib
import math
import os
import re
import time

from typing import List, Optional, Tuple

import work_dao as dao


VERSION = 0.4

# Formats
TIME_FORMAT_READABLE = "%H:%M"
TIME_FORMAT_READABLE_FULL = TIME_FORMAT_READABLE + " on %A, %d.%m.%Y"

# Commands
START_NAMES =  ["start",  "1"]
STOP_NAMES =   ["stop",   "0"]
CANCEL_NAMES = ["cancel", "c"]
PAUSE_NAMES =  ["pause",  "p"]
STATUS_NAMES = ["status", "s"]
HOURS_NAMES =  ["hours",  "h"]

REHASH_NAME =   "rehash"
MAINTENANCE_NAMES = [REHASH_NAME]

TIME_MODES = START_NAMES + STOP_NAMES

# Status flag
class RunStatus(Enum):
	STOPPED = 0
	RUNNING = 1


def main() -> None:
	parser = argparse.ArgumentParser(prog="work")
	parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))
	parser.add_argument("--debug", "-d", action="store_true")
	parser.add_argument("--dry-run", "-y", action="store_true", dest="dry_run")

	modes = parser.add_subparsers(title="modes", dest="mode")

	start_mode = modes.add_parser(START_NAMES[0], aliases=START_NAMES, help="Start the protocol")
	start_mode.set_defaults(func=start)

	stop_mode = modes.add_parser(STOP_NAMES[0], aliases=STOP_NAMES, help="Stop the protocol")
	stop_mode.set_defaults(func=stop)

	# Shared start / stop flags
	# work start
	# work stop --at 12:20 / -a 9
	# work start --from -10 / -f 10
	for time_mode_parser in [start_mode, stop_mode]:
		time_mode_parser.add_argument("--at", "-a", metavar="TIME",
			help="The specified time (exact), such as \"12:1\", \"01:30\", or \"2:2\".")
		time_mode_parser.add_argument("--on", "-o", metavar="DATE",
			help="The date to use in the form d(.| )m.?, such as \"1.1.\", \"12 2\", or \"28.1\".")

	pause_mode = modes.add_parser(PAUSE_NAMES[0], aliases=PAUSE_NAMES, help="Conveniently add a pause.")
	pause_mode.set_defaults(func=pause)
	pause_time_message = "Enter a time (1:20 / 12:1) or \"now\" for now (rounded)."
	pause_mode.add_argument("p_from", metavar="TIME", help="Pause start time (exact). " + pause_time_message)
	pause_mode.add_argument("p_until", metavar="TIME", help="Pause end time (exact). " + pause_time_message)

	cancel_mode = modes.add_parser(CANCEL_NAMES[0], aliases=CANCEL_NAMES, help="Cancel the current run")
	cancel_mode.set_defaults(func=cancel)

	status_mode = modes.add_parser(STATUS_NAMES[0], aliases=STATUS_NAMES, help="Print the current status")
	status_mode.set_defaults(func=status)

	hours_mode = modes.add_parser(HOURS_NAMES[0], aliases=HOURS_NAMES, help="Print the hours worked")
	hours_mode.set_defaults(func=hours)

	# Maintenance modes

	rehash_mode = modes.add_parser(REHASH_NAME, help="Recompute the info file after manual edits.")
	rehash_mode.set_defaults(func=rehash)

	args = parser.parse_args()

	# For lack of a required flag
	if args.mode is None:
		parser.print_usage()
		sys.exit(2)

	if args.on and not args.at:
		print("To use the --on flag, also specify a time with --at.")
		sys.exit(2)

	if args.dry_run:
		print(">>> Dry run: Only output <<<")

	try:
		# Only verify the protocol for non-maintenance modes
		if args.mode not in MAINTENANCE_NAMES:
			dao.ensure_protocol_integrity()

		args.func(args)
	# Invalid operations are considered part of the program flow and printed
	except InvalidOperationWarning as warn:
		print(warn)
		sys.exit(1)
	# Exceptions are handled depending on the mode
	except Exception as err:
		# Debug mode: Raise
		if args.debug:
			raise err

		# Normal mode: In case of an exception, print the message and exit.
		print("ERROR: {}".format(err))
		sys.exit(1)


### Modes ###


def start(args) -> None:
	"""	Start the protocol based on the given arguments. """
	start_time:dt.datetime = get_time(args)
	_start(start_time=start_time, dry_run=args.dry_run)


def _start(start_time:dt.datetime, dry_run:bool = False) -> None:
	"""	Start the protocol with the given start time. """

	if dao.run_active():
		raise InvalidOperationWarning("Can't start protocol – a run is still active!")

	# TODO Check for overlap with existing protocol entry?

	if not dry_run:
		dao.start_run(start_time)

	print("Started work at {}".format(start_time.strftime(TIME_FORMAT_READABLE_FULL)))


def stop(args) -> None:
	""" Stop the protocol based on the given arguments. """
	end_time:dt.datetime = get_time(args)
	_stop(end_time, args.dry_run)


def _stop(end_time:dt.datetime, dry_run:bool = False) -> None:
	""" Stop the protocol with the given end time. """

	start_time:Optional[dt.datetime] = dao.get_start_time()

	if start_time is None:
		raise InvalidOperationWarning("Can't stop protocol – no run is currently active!")

	if end_time < start_time:
		raise ValueError("Requested end time is before the start time {}".format(start_time.strftime(TIME_FORMAT_READABLE_FULL)))

	if end_time.date() != start_time.date():
		raise ValueError(
			"Dates of start and end time differ!\n"
			+ "Start date:          {}\n".format(start_time.strftime("%d.%m.%Y"))
			+ "Requested stop date: {}".format(end_time.strftime("%d.%m.%Y"))
		)

	if end_time == start_time:
		dao.cancel_run()
		print("End time is identical to start time – run cancelled.")
		return

	# Preconditions met: Run can be stopped.
	if not dry_run:
		dao.stop_run(end_time)

	print("Stopped work at {}".format(end_time.strftime(TIME_FORMAT_READABLE_FULL)))


def pause(args) -> None:
	""" Add a pause. Convenience function for stop + start. """

	if not dao.run_active():
		raise InvalidOperationWarning("Can't add pause – no run is currently active!")

	# 1. Stop at the beginning of the pause
	end_time:dt.datetime = _parse_pause_time_str(args.p_from)
	# 2. Restart at the end of the pause
	start_time:dt.datetime = _parse_pause_time_str(args.p_until)

	if args.dry_run:
		print("Would stop the current run at {} and restart work at {}".format(
			end_time.strftime(TIME_FORMAT_READABLE_FULL),
			start_time.strftime(TIME_FORMAT_READABLE_FULL)))
		return

	_stop(end_time=end_time, dry_run=args.dry_run)
	_start(start_time=start_time, dry_run=args.dry_run)


def _parse_pause_time_str(time:str) -> dt.datetime:
	""" Parse the input to the arguments of 'pause'. """

	if time == "now":
		return get_time_rounded(_dt_now_stripped(), STOP_NAMES[0])

	return parse_time_str(time)


def cancel(args) -> None:
	""" Cancels the current run. """

	if not dao.run_active():
		print("No active run")
	else:
		if not args.dry_run:
			dao.cancel_run()
		print("Run cancelled")


def status(args) -> None:
	""" Print the current status. """

	start_time:Optional[dt.datetime] = dao.get_start_time()

	if start_time is None:
		print("Inactive")
	else:
		print("Active since {}".format(start_time.strftime(TIME_FORMAT_READABLE)))


def hours(args) -> None:
	""" Print the hours worked. Currently only supports today. """

	active_start:Optional[dt.datetime] = dao.get_start_time()

	now:dt.datetime = _dt_now_stripped()
	todays_records:List[Tuple[dt.datetime, dt.datetime]] = dao.get_entries(
		year=now.year, month=now.month, day=now.day)

	minutes_protocol:float = 0.0
	for rec_start, rec_end in todays_records:
		delta:float = _minutes_difference(start=rec_start, end=rec_end)
		minutes_protocol += delta

	minutes_active_run:float = 0.0

	if active_start is not None:
		minutes_active_run = _minutes_difference(start=active_start, end=now)

	total_minutes = minutes_protocol + minutes_active_run
	message = "{} for today".format(_timedelta_str(total_minutes))

	if dao.run_active():
		message += "\n > {} on record".format(_timedelta_str(minutes_protocol))
		message += "\n > {} from the currently active run".format(_timedelta_str(minutes_active_run))
	else:
		message += " (no run active)"

	print(message)


def _minutes_difference(start:dt.datetime, end:dt.datetime) -> float:
	return (end - start) / dt.timedelta(minutes=1)


def _timedelta_str(minutes:float) -> str:
	""" Return a string representing the hours (e.g. 2.5) as HH:MM (e.g. 2 h 30 m). """
	only_hours:int = int(minutes // 60)
	only_minutes:int = int(minutes % 60)
	return "{} h {} m".format(only_hours, only_minutes)


def rehash(args) -> None:
	""" Recompute the info file hash (after reconfirming). """

	userSays:str = input("Do you really want to update the info file? This will validate all possibly erroneous manual edits! [y/N]\n")
	if userSays.lower() in "yj":
		dao.update_info_file()
		print("Hash updated")
	else:
		print("Cancelled")


### Shared functionality ###


def get_time(args) -> dt.datetime:
	"""
	Evaluate the args how a time is supposed to be calculated.
	Given with --at: Return it.
	Not given: Calculate based on current time

	Modes:
	- (nothing) : current time, rounded
	- --at XX   : complete time

	Optional flags:
	- --on YY   : date

	Keyword arguments:
	- args          : command line args, containing all required info
	"""

	# First get the date
	result_date:Optional[dt.date] = None

	# Date specified by --on
	if args.on:
		result_date = parse_date_str(args.on)
	# No date given – use today
	else:
		result_date = dt.date.today()

	# Now get the time

	# Time specified by --at – parse and combine with result date
	if args.at:
		given_time:dt.datetime = parse_time_str(args.at)
		return dt.datetime.combine(result_date, given_time.time())
	# No time given – use current time on result date and round
	else:
		result:dt.datetime = dt.datetime.combine(result_date, _dt_now_stripped().time())
		return get_time_rounded(result, args.mode)


def parse_date_str(argument: str) -> dt.date:
	"""
	Return the date corresponding to the given string.
	Possible inputs:
	- 1.1. / 12.02. (%d.%m.)
	- 25.2.19 / 9.9.20 (%d.%m.%y)

	When no year is given, the current year is assumed.
	"""

	# Match groups: 1 = day, 2 = month, 3 = year
	date_pattern = r"(\d{1,2})\.(\d{1,2})\.(\d{2})?"

	match = re.fullmatch(date_pattern, argument)
	if not match:
		raise ValueError("String given to --on invalid; see --help")

	day = int(match.group(1))
	month = int(match.group(2))

	# The year might not be given; in that case we use the current year
	year:int = dt.date.today().year
	given_year:Optional[str] = match.group(3)
	if given_year is not None:
		year = int("20" + given_year)

	return dt.date(year=year, month=month, day=day)


def parse_time_str(argument: str) -> dt.datetime:
	"""
	Return the time corresponding to the given string.
	Possible inputs:
	- 1:1 / 12:30 / 15:9 (%H:%M)
	- 2 / 19 / 23 (%H)
	"""

	if re.fullmatch(r"\d{1,2}", argument):
		argument += ":00"

	match = re.fullmatch(r"(\d{1,2}):(\d{1,2})", argument)

	if not match:
		raise ValueError("String given to --at invalid; see --help")

	hour = int(match.group(1))
	minute = int(match.group(2))

	return _dt_now_stripped().replace(hour=hour, minute=minute)


def get_time_rounded(baseline: dt.datetime, mode: str, buckets:int = 15) -> dt.datetime:
	"""
	Round the given baseline time down (mode start) or up (mode stop).
	returns : the resulting struct_time

	Keyword arguments:
	- baseline_time : The baseline (datetime object)
	- mode          : start (down) or stop (up)
	- buckets       : time buckets to round to (default=15)

	Returns: a datetime object
	"""

	check_parameters_get_time(baseline=baseline, mode=mode, buckets=buckets)

	modulo_min = baseline.minute % buckets

	# Time is already rounded
	if modulo_min == 0:
		return baseline

	offset = dt.timedelta(minutes=-modulo_min)

	# start: Round down (done); stop: Round up (+buckets)
	if mode in STOP_NAMES:
		offset += dt.timedelta(minutes=buckets)

	return baseline + offset


def check_parameters_get_time(
		baseline:dt.datetime = None,
		mode:str = None,
		offset:int = None,
		buckets: int = None
	) -> None:
	""" Checks all given parameters. """

	if baseline is not None and not isinstance(baseline, dt.datetime):
		raise TypeError("baseline_time needs to be given as a datetime; got: {} of type {}"
			.format(baseline, type(baseline)))

	if offset is not None and not isinstance(offset, (int, float)):
		raise TypeError("offset needs to be given as an int or float; got: {} of type {}"
			.format(offset, type(offset)))

	if mode is not None and mode not in TIME_MODES:
		raise ValueError("mode expected to be one of {}; got: {}".format(TIME_MODES, mode))

	if buckets is not None and (buckets < 1 or buckets > 60):
		raise ValueError("buckets expected to be in range [1, 60]; got: {}".format(buckets))


### Convenience functions ###


def _datetime_from_struct_time(struct_time: time.struct_time) -> dt.datetime:
	return dt.datetime.fromtimestamp(time.mktime(struct_time))


def _dt_now_stripped() -> dt.datetime:
	""" Return the current time, with seconds and microseconds set to 0. """
	return dt.datetime.now().replace(second=0, microsecond=0)


### Warnings and Exceptions ###


class InvalidOperationWarning(Warning):
	pass


### Main program trigger ###

if __name__ == "__main__":
	main()
