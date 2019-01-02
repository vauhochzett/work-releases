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
import os
import re
import time

import work_dao as dao


VERSION = 0.3

# Formats
TIME_FORMAT_READABLE = "%H:%M (on %d.%m.%Y)"

# Commands
START_NAMES =  ["start", "1"]
STOP_NAMES =   ["stop", "0"]
CANCEL_NAMES = ["cancel", "c"]
STATUS_NAMES = ["status", "s"]

TIME_MODES = START_NAMES + STOP_NAMES

# Status flag
class RunStatus(Enum):
	STOPPED = 0
	RUNNING = 1


def main() -> None:
	parser = argparse.ArgumentParser(prog="work")
	parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))
	parser.add_argument("--debug", "-d", action="store_true")

	modes = parser.add_subparsers(title="modes", dest="mode")

	start_mode = modes.add_parser(START_NAMES[0], aliases=START_NAMES, help="Start the protocol")
	start_mode.set_defaults(func=start)

	stop_mode = modes.add_parser(STOP_NAMES[0], aliases=STOP_NAMES, help="Stop the protocol")
	stop_mode.set_defaults(func=stop)

	cancel_mode = modes.add_parser(CANCEL_NAMES[0], aliases=CANCEL_NAMES, help="Cancel the current run")
	cancel_mode.set_defaults(func=cancel)

	status_mode = modes.add_parser(STATUS_NAMES[0], aliases=STATUS_NAMES, help="Print the current status")
	status_mode.set_defaults(func=status)

	# Shared start / stop flags
	# work start
	# work stop --at 12:20 / -a 9
	# work start --from -10 / -f 10
	for time_mode_parser in [start_mode, stop_mode]:
		time_group = time_mode_parser.add_mutually_exclusive_group()
		time_group.add_argument("--at", "-a", metavar="TIME",
			help="Start at the specified time (exact)")
		time_group.add_argument("--from", "-f", dest="from_", metavar="OFFSET", type=int,
			help="Start at the current time minus (-x) or plus (x) the given offset")

	args = parser.parse_args()

	# For lack of a required flag
	if args.mode is None:
		exit_with(parser.format_usage())

	try:
		# Verify the protocol integrity
		dao.ensure_protocol_integrity()

		# Run
		args.func(args)
	# In case of an exception, print the message and exit.
	except Exception as err:
		if (args.debug):
			raise err
		else:
			error(err)


### Modes ###


def start(args) -> None:
	"""
	Start the protocol with the given start time.
	Exits on termination.
	"""

	if dao.run_active():
		exit_with("Can't start protocol – a run is still active!")

	start_time_dt = get_time(args)
	dao.start_run(start_time_dt)

	exit_with("Started work at {}".format(start_time_dt.strftime(TIME_FORMAT_READABLE)))


def stop(args) -> None:
	"""
	Stop the protocol with the given end time.
	Exits on termination.
	"""

	start_time_dt = dao.get_start_time()

	if start_time_dt is None:
		exit_with("Can't stop protocol – no run is currently active!")

	end_time_dt = get_time(args)

	if end_time_dt < start_time_dt:
		exit_with("Requested end time is before the start time {}".format(start_time_dt.strftime(TIME_FORMAT_READABLE)))

	if end_time_dt == start_time_dt:
		dao.cancel_run()
		exit_with("End time is identical to start time – run cancelled.")

	# Preconditions met: Run can be stopped.
	dao.stop_run(end_time_dt)
	exit_with("Stopped work at {}".format(end_time_dt.strftime(TIME_FORMAT_READABLE)))


def cancel(args) -> None:
	"""
	Cancels the current run.
	Exits on termination.
	"""

	if not dao.run_active():
		exit_with("No active run")
	else:
		dao.cancel_run()
		exit_with("Run cancelled")


def status(args) -> None:
	"""
	Print the current status.
	Exits on termination.
	"""

	start_time_dt = dao.get_start_time()

	if start_time_dt == None:
		exit_with("Inactive")
	else:
		exit_with("Started at {}".format(start_time_dt.strftime(TIME_FORMAT_READABLE)))


### Shared functionality ###


def get_time(args) -> dt.datetime:
	"""
	Evaluate the args how a time is supposed to be calculated.
	Given with --at: Return it.
	Not given or based on offset: Calculate based on current time

	Modes:
	- --at XX   : complete time
	- --from XX : current time, offset by given value
	- (nothing) : current time, rounded

	Keyword arguments:
	- args          : command line args, containing all required info
	"""

	time_dt = None
	baseline_dt = dt.datetime.now()

	if args.at:
		# Parse the given time
		time_dt = parse_at_parameter(args.at)
	elif args.from_:
		# Baseline offset by given number of minutes
		time_dt = get_time_offset(baseline_dt, args.mode, args.from_)
	else:
		# Use baseline time and round
		time_dt = get_time_rounded(baseline_dt, args.mode)

	# Round the time to 0 seconds
	return time_dt.replace(second=0, microsecond=0)


def parse_at_parameter(argument: str) -> dt.datetime:
	"""
	Return the time corresponding to the given string.
	Possible inputs:
	- 1:1 / 12:30 / 15:9 (%H:%M)
	- 2 / 19 / 23 (%H)

	Returns: a datetime object
	"""

	if re.fullmatch(r"\d{1,2}", argument):
		argument += ":00"

	match = re.fullmatch(r"(\d{1,2}):(\d{1,2})", argument)

	if not match:
		raise ValueError("String given to --at can only be of format \\d{1,2} or \\d{1,2}:\\d{1,2}")

	hour = int(match.group(1))
	minute = int(match.group(2))

	return dt.datetime.now().replace(hour=hour, minute=minute)


def get_time_offset(baseline: dt.datetime, mode: str, offset: int) -> dt.datetime:
	"""
	Return the given time offset by the given minutes.
	Rounds the input time to the nearest 5-minute bucket, based on the given mode.

	Returns: a datetime object
	"""

	check_parameters_get_time(baseline=baseline, mode=mode, offset=offset)

	# Round to the nearest 5-minute bucket
	baseline = get_time_rounded(baseline, mode, buckets=5)

	delta = dt.timedelta(minutes=offset)
	return baseline + delta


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


### Output ###


def exit_with(msg: str) -> None:
	""" Print message and exit. """
	print(msg)
	sys.exit(0)


def error(err) -> None:
	""" Print error and exit. """
	print("ERROR: {}".format(err))
	sys.exit(1)


### Convenience functions ###


def _datetime_from_struct_time(struct_time: time.struct_time) -> dt.datetime:
	return dt.datetime.fromtimestamp(time.mktime(struct_time))


### Main program trigger ###

if __name__ == "__main__":
	main()
