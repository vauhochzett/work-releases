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

from typing import Dict, List, Optional, Tuple

from components import util
from components.consts import DIRECTORY, DIRECTORY_DEBUG
from components.container import Record, ProtocolMeta
from components.work_dao import WorkDao
from components.rc_dao import RC


VERSION = 0.8
NAME = "work"

# Formats
TIME_FORMAT = "%H:%M"
DATE_FORMAT = "%d.%m.%Y"
DATE_FORMAT_FULL = "%A, " + DATE_FORMAT

# Commands
START_NAME =    "start"
STOP_NAME =     "stop"
CANCEL_NAME =   "cancel"
RESTART_NAME =  "restart"
PAUSE_NAME =    "pause"
ADD_NAME =      "add"
STATUS_NAMES = ["status", "s"]
HOURS_NAMES =  ["hours", "h"]
LIST_NAMES =   ["list",   "ls"]
EDIT_NAMES =   ["edit",   "e"]
REMOVE_NAMES = ["remove", "rm"]

REHASH_NAME =   "rehash"
SEE_NAME    =   "see"
RC_NAME	    =   "rc"
MAINTENANCE_NAMES = [REHASH_NAME, SEE_NAME, RC_NAME]


class RoundingMode(Enum):
	NONE = 0
	DOWN = 1
	UP = 2


class Work(object):

	def __init__(self):
		self.dao:WorkDao = None
		self.configuration:RC = None


	def _reinit(self, base_dir:str, load_rc:bool) -> None:
		""" Connect the DAO and load the RC """

		# Connect the DAO
		self.dao = WorkDao(base_dir)

		# Load configuration
		if load_rc:
			self.configuration = RC.load_rc()
			self.verify_configuration()


	def main(self) -> None:
		parser = argparse.ArgumentParser(prog=NAME)
		parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))
		parser.add_argument("--debug", "-d", action="store_true", help="Use a debug directory")
		parser.add_argument("--dry-run", "-y", action="store_true", help="Only print output")

		modes = parser.add_subparsers(title="modes", dest="mode")

		# Shared help texts
		date_help_text = "Either a date (such as \"12.\", \"1.1.\" or \"5.09.19\"), or either \"today\" or \"yesterday\"."
		time_help_text = "Either a time (such as \"1:20\" or \"12:1\") or \"now\" for the current time (rounded)."

		# SINGLE TIME modes

		start_mode = modes.add_parser(START_NAME, help="Start the protocol")
		start_mode.set_defaults(func=self.start)

		stop_mode = modes.add_parser(STOP_NAME, help="Stop the protocol")
		stop_mode.set_defaults(func=self.stop)

		# start / stop have a single time argument
		for single_time_mode in [start_mode, stop_mode]:
			single_time_mode.add_argument("time", metavar="TIME", help=time_help_text)

		# DOUBLE TIME modes

		add_mode = modes.add_parser(ADD_NAME, help="Add a protocol entry")
		add_mode.set_defaults(func=self.add)
		add_mode.add_argument("--date", "-d", metavar="DATE", help=date_help_text)

		pause_mode = modes.add_parser(PAUSE_NAME, help="Conveniently add a pause.")
		pause_mode.set_defaults(func=self.pause)

		# add / pause have two time arguments
		for double_time_mode in [add_mode, pause_mode]:
			double_time_mode.add_argument("time_from", metavar="TIME", help="Start time. " + time_help_text)
			double_time_mode.add_argument("time_to", metavar="TIME", help="End time. " + time_help_text)

		# STATE dependent modes

		cancel_mode = modes.add_parser(CANCEL_NAME, help="Cancel the current run")
		cancel_mode.set_defaults(func=self.cancel)

		restart_mode = modes.add_parser(RESTART_NAME, help="Restart the last run today")
		restart_mode.set_defaults(func=self.restart)

		status_mode = modes.add_parser(STATUS_NAMES[0], aliases=STATUS_NAMES[1:], help="Print the current status")
		status_mode.set_defaults(func=self.status)
		status_mode.add_argument("--oneline", "-o", action="store_true", help="Print status in one line.")

		hours_mode = modes.add_parser(HOURS_NAMES[0], aliases=HOURS_NAMES[1:], help="Calculate hours worked")
		hours_mode.set_defaults(func=self.hours)
		hours_mode.add_argument("--workday", "-d", action="store_true", dest="h_workday",
			help="Also show the end time of a complete workday with respect to the week balance.")
		hours_mode.add_argument("--balance", "-b", action="store_true", dest="h_balance",
			help="Also show the current week balance, including all hours worked today.")
		hours_mode.add_argument("--until", "-u", metavar="TIME", dest="h_until",
			help="Also show the hours that will have been worked at the given time.")
		hours_target = hours_mode.add_mutually_exclusive_group()
		target_arg_help_text_stub = "Also show the end time for "
		hours_target.add_argument("--target", "-t", metavar="H", dest="h_target", type=int,
			help="Default. " + target_arg_help_text_stub + "a workday of the specified length")
		hours_target.add_argument("--eight", "-8", action="store_const", dest="h_target", const=8,
			help=target_arg_help_text_stub + "an 8 hour day (equivalent to --target 8).")
		hours_mode.add_argument("--no-pause", "-n", action="store_true", dest="h_no_pause",
			help="Do not assume a pause when calculating the \"time finished\".")

		# PROTOCOL interaction modes

		list_mode = modes.add_parser(LIST_NAMES[0], aliases=LIST_NAMES[1:], help="List protocol entries")
		list_mode.set_defaults(func=self.list_entries)
		list_mode_modes = list_mode.add_mutually_exclusive_group()
		list_mode_modes.add_argument("--date", "-t", metavar="DATE", help="Default: Today. " + date_help_text)
		list_mode_modes.add_argument("--day", "-d", metavar="DAY",
			help="A weekday (full or abbreviated), such as \"Mon\", \"su\" or \"wednesday\".")
		list_mode_modes.add_argument("--period", "-p", metavar="DATE", nargs=2, help="List a specified period.")
		list_mode_modes.add_argument("--week", "-w", action="store_true", help="List the current week.")
		list_mode_modes.add_argument("--month", "-m", action="store_true", help="List the current month.")
		list_mode.add_argument("--list-empty", "-e", action="store_true", help="Include empty days.")
		list_mode.add_argument("--include-active", "-i", action="store_true", help="Include the active run.")

		day_mode = modes.add_parser("day", help="Shorthand for list --include_active")
		day_mode.set_defaults(func=self.day)

		edit_mode = modes.add_parser(EDIT_NAMES[0], aliases=EDIT_NAMES[1:], help="Edit the protocol")
		edit_mode.set_defaults(func=self.edit)

		remove_mode = modes.add_parser(REMOVE_NAMES[0], aliases=REMOVE_NAMES[1:], help="Remove records from the protocol")
		remove_mode.set_defaults(func=self.remove)

		for manipulation_mode in [edit_mode, remove_mode]:
			manipulation_mode.add_argument("--date", "-d", metavar="DATE", help=date_help_text)

		# MAINTENANCE modes

		rehash_mode = modes.add_parser(REHASH_NAME, help="Recompute the info file after manual edits.")
		rehash_mode.set_defaults(func=self.rehash)

		see_mode = modes.add_parser(SEE_NAME, help="See protocol info")
		see_mode.set_defaults(func=self.see)
		see_mode.add_argument("s_target", choices=["dir", "holidays", "autopause"], help="What to see")

		rc_mode = modes.add_parser(RC_NAME, help="Interface to the runtime configuration file")
		rc_mode.set_defaults(func=self.rc)
		rc_mode_modes = rc_mode.add_mutually_exclusive_group()
		rc_mode_modes.add_argument("--path", "-p", action="store_true",
			help="Default mode: Print the path of the runtime configuration file.")
		rc_mode_modes.add_argument("--create", "-c", action="store_true",
			help="Create a default runtime configuration with all currently active options.")

		args = parser.parse_args()

		# For lack of a required flag
		if args.mode is None:
			parser.print_usage()
			sys.exit(2)

		if args.dry_run:
			print(">>> Dry run: Only output <<<")

		try:
			# Connect DAO with normal or debug dir and, if not in RC mode, load RC file
			base_dir = DIRECTORY if not args.debug else DIRECTORY_DEBUG
			load_rc = args.mode != RC_NAME
			self._reinit(base_dir=base_dir, load_rc=load_rc)

			# Only verify the protocol and state for non-maintenance modes
			if args.mode not in MAINTENANCE_NAMES:
				self.dao.ensure_protocol_integrity()

				# Restore the state if erroneous, exit if done so.
				self.fix_state()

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
			print(Color.color("ERROR", Color.RED) + ": {}".format(err))
			sys.exit(1)


	def fix_state(self) -> None:
		"""
		Fix a possibly invalid state. Exits if an invalid state is detected.
		Currently only checks for an active run on a different date than today.
		"""

		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		if active_start is None or active_start.date() == dt.date.today():
			return

		# Forgot to stop a run: Run is active, but start date is not today
		print("Invalid state detected! A run started at {} is still active.\n".format(self._readable_dt(active_start)))

		# Read input, strip and lower
		user_says:str = input(
			"To add to protocol, enter an end time (%H:%M). Cancel the run with \"cancel\", abort with \"abort\":\n"
		).strip().lower()

		if user_says == "abort":
			print("Aborted")
			sys.exit(1)
		elif user_says == "cancel":
			self.dao.cancel_run()
		else:
			# If the string is not parseable, this will raise an exception
			parsed_time:dt.time = self.parse_time_str(user_says)
			end_time:dt.datetime = dt.datetime.combine(active_start, parsed_time)
			self._stop(end_time=end_time)

		print("\nState fixed. Please re-try.")
		sys.exit(1)


	def verify_configuration(self) -> None:
		"""
		Ensure that the configuration contains all necessary info.
		Checks:
		- If reduced hour days for the current year exist.
		- If a valid autopause was added.
		"""

		reduced_hour_days:Dict[dt.date, float] = self.configuration.reduced_hour_days
		current_year:int = dt.date.today().year
		has_current_year:bool = False
		for day, _ in reduced_hour_days.items():
			if day.year == current_year:
				has_current_year = True
				break

		if not has_current_year:
			raise IOError("RC file " + RC.path() + " does not contain reduced hour days"
				+ " for " + str(current_year) + ". Please add at least one.")

		autopause:Optional[Dict[str, dt.time]] = self.configuration.autopause
		if autopause is not None:
			if autopause[RC.ap_start_k] >= autopause[RC.ap_end_k]:
				raise IOError("RC file " + RC.path() + " contains invalid hours for autopause; "
					+ "\"" + RC.ap_start_k + "\" has to lie before \"" + RC.ap_end_k + "\". "
					+ "To disable the function, set the value to null.")


	### Argument parsing / Step two ###


	def get_single_time(self, args) -> dt.datetime:
		""" Resolve the single time argument (start, stop). """

		time_arg = args.time
		# start and stop do not allow a date other than today
		baseline_date:dt.date = dt.date.today()
		rounding_mode:RoundingMode = self.get_rounding_mode(args)

		single_time:dt.datetime = self.resolve_time_argument(
			argument=time_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)

		return single_time


	def get_time_from_and_to(self, args, baseline_date:dt.date) -> Tuple[dt.datetime, dt.datetime]:
		""" Resolve the from and to time arguments. """

		time_from_arg = args.time_from
		time_to_arg = args.time_to
		rounding_mode:RoundingMode = self.get_rounding_mode(args)

		time_from:dt.datetime = self.resolve_time_argument(
			argument=time_from_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)
		time_to:dt.datetime = self.resolve_time_argument(
			argument=time_to_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)

		return (time_from, time_to)


	def get_date(self, args) -> dt.date:
		"""
		Evaluate the args to find the requested date.
		Modes:
		- Nothing given : Today
		- --date YY       : Parse specified date
		"""

		result_date:Optional[dt.date] = None

		# Date specified by --on
		if args.date:
			result_date = self.resolve_date_argument(args.date)
		# No date given – use today
		else:
			result_date = dt.date.today()

		return result_date


	### Sub-functionality


	def resolve_time_argument(
		self, argument: str, baseline_date: dt.date, rounding_mode: RoundingMode
	) -> dt.datetime:
		""" Parse the input to the time argument. """

		if argument == "now":
			baseline_time = self._dt_now_stripped().time()
			baseline_datetime = dt.datetime.combine(baseline_date, baseline_time)
			return self.round_time(baseline_datetime, rounding_mode)

		parsed_time = self.parse_time_str(argument)
		return dt.datetime.combine(baseline_date, parsed_time)


	def round_time(self, baseline_datetime: dt.datetime, rounding_mode: RoundingMode, buckets:int = 15) -> dt.datetime:
		"""
		Round the given baseline_datetime based on the given rounding_mode.

		Keyword arguments:
		- baseline_time : The baseline (datetime object)
		- mode          : start (down) or stop (up)
		- buckets       : time buckets to round to (default=15)
		"""

		if buckets is not None and (buckets < 1 or buckets > 60):
			raise ValueError("buckets expected to be in range [1, 60]; got: {}".format(buckets))

		modulo_min = baseline_datetime.minute % buckets

		# Time is already rounded / no rounding specified
		if modulo_min == 0 or rounding_mode == RoundingMode.NONE:
			return baseline_datetime

		offset = dt.timedelta(minutes=-modulo_min)

		# We have currently rounded down; to round up, add exactly one bucket
		if rounding_mode == RoundingMode.UP:
			offset += dt.timedelta(minutes=buckets)

		return baseline_datetime + offset


	def parse_time_str(self, argument: str) -> dt.time:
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
			raise ValueError("Invalid time string \"" + argument + "\" given; see --help")

		hour = int(match.group(1))
		minute = int(match.group(2))

		return dt.time(hour=hour, minute=minute)


	def resolve_date_argument(self, argument: str) -> dt.date:
		""" Parse the input to the date argument. """

		if argument == "today":
			return dt.date.today()
		elif argument == "yesterday":
			return dt.date.today() - dt.timedelta(days=1)

		return self.parse_date_str(argument)


	def parse_date_str(self, argument: str) -> dt.date:
		"""
		Return the date corresponding to the given string.
		Possible inputs:
		- 12. (%d.)
		- 1.1. / 12.02. (%d.%m.)
		- 25.2.19 / 9.9.20 (%d.%m.%y)

		When no year is given, the current year is assumed.
		"""

		# Match groups: 1 = day, 2 = month + year, 3 = month, 4 = year
		date_pattern = r"(\d{1,2})\.((\d{1,2})\.(\d{2})?)?"

		match = re.fullmatch(date_pattern, argument)
		if not match:
			raise ValueError("String given to --date invalid; see --help")

		day = int(match.group(1))

		# The month and year might not be given; in that case we use the current one
		today = dt.date.today()

		given_month:Optional[str] = match.group(3)
		month = int(given_month) if given_month is not None else today.month
		given_year:Optional[str] = match.group(4)
		year:int = int("20" + given_year) if given_year is not None else today.year

		return dt.date(year=year, month=month, day=day)


	def get_rounding_mode(self, args) -> RoundingMode:
		""" Evaluate the args to find the required rounding mode. """
		if args.mode == START_NAME:
			return RoundingMode.DOWN
		elif args.mode == STOP_NAME:
			return RoundingMode.UP
		else:
			return RoundingMode.NONE


	def resolve_day_argument(self, argument:str) -> dt.date:
		days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
		match:Tuple[int, float] = (0, 0.0)
		argument = argument.lower()
		for day_name in days:
			# Full match
			if argument == day_name:
				match = (days.index(day_name), 1.0)
				break
			# Partial match, e. g. "mon" for "monday" -> 50 %
			elif day_name.startswith(argument):
				new_match = len(day_name) / len(argument)
				if new_match > match[1]:
					match = (days.index(day_name), new_match)
		if match[1] == 0.0:
			raise ValueError("Given argument does not match anything")

		day_index = match[0]
		return self._containing_week(dt.date.today())[day_index]


	### Modes ###


	# start #

	def start(self, args) -> None:
		"""	Start the protocol based on the given arguments. """

		start_time = self.get_single_time(args)
		self._start(start_time=start_time, dry_run=args.dry_run)


	def _start(self, start_time:dt.datetime, dry_run:bool = False) -> None:
		"""	Start the protocol with the given start time. """

		if self.dao.run_active():
			raise InvalidOperationWarning.cant("start protocol", "a run is still active")

		if self.dao.has_entry(start_time=start_time):
			raise InvalidOperationWarning.cant("start protocol", "an existing protocol entry overlaps with the specified time")

		if start_time.date() != dt.date.today():
			raise InvalidOperationWarning.cant("start protocol", "starting time needs to be today")

		# Allows starting only a few minutes early
		m:float = 10
		if start_time > (dt.datetime.now() + dt.timedelta(minutes=m)):
			raise InvalidOperationWarning.cant("start protocol", "starting time may not be more than %s minutes in the future" % m)

		if not dry_run:
			self.dao.start_run(start_time)

		print("Started work at {}".format(self._readable_dt(start_time)))


	# stop #

	def stop(self, args) -> None:
		""" Stop the protocol based on the given arguments. """
		end_time:dt.datetime = self.get_single_time(args)
		self._stop(end_time=end_time, check_autopause=True, dry_run=args.dry_run)


	def _stop(self, end_time:dt.datetime, check_autopause:bool = False, dry_run:bool = False) -> None:
		""" Stop the protocol with the given end time. """

		start_time:Optional[dt.datetime] = self.dao.get_start_time()

		if start_time is None:
			raise InvalidOperationWarning.cant("stop protocol", "no run is currently active")

		self._can_i_add_this(start_time=start_time, end_time=end_time, operation="stop protocol")

		if end_time == start_time:
			self.dao.cancel_run()
			print("End time is identical to start time – run cancelled.")
			return

		if check_autopause:
			self._autopause(start_time=start_time, end_time=end_time, dry_run=dry_run)

		# Preconditions met: Run can be stopped.
		if not dry_run:
			self.dao.stop_run(end_time)

		print("Stopped work at {}".format(self._readable_dt(end_time)))


	def _autopause(self, start_time:dt.datetime, end_time:dt.datetime, dry_run:bool = False) -> None:
		""" Check if autopause applies and, if it does, add a pause. Calls _pause(). """

		# Condition 1: autopause requested in RC
		# Warning! This check is required for calls to get_autopause_times_*() below!
		if not self.configuration.autopause:
			return

		# These values are valid, as they are checked in verify_configuration()
		pause_start:dt.datetime
		pause_end:dt.datetime
		pause_start, pause_end = self.configuration.get_autopause_times_today()

		# Condition 2: Autopause affects run based on current rules (see function definition)
		if not self._autopause_affects_slot(
			slot=Record(start=start_time, end=end_time),
			autopause=Record(start=pause_start, end=pause_end)):
			return

		now:dt.datetime = self._dt_now_stripped()
		readable_pause_times:Tuple[str, str] = self.configuration.get_autopause_times_strf(TIME_FORMAT)

		# Condition 3: Pause lies in the past
		if pause_end >= now:
			print("Autopause from %s to %s was not added – pause lies in the future!" % readable_pause_times)
			return

		self._pause(pause_start=pause_start, pause_end=pause_end, dry_run=dry_run)

		print("Added autopause from %s to %s. (Disable this function in the RC file.)" % readable_pause_times)


	def _autopause_affects_slot(self, slot:Record, autopause:Record) -> bool:
		""" Checks whether the given autopause would be triggered by the given slot. """
		# Condition: Run started 15+ min before pause and ended 15+ min after it
		expected_delta:dt.timedelta = dt.timedelta(minutes=15)
		return ((slot.start + expected_delta) <= autopause.start
			    and (slot.end - expected_delta) >= autopause.end)


	# add #

	def add(self, args) -> None:
		""" Add a protocol entry consisting of start time, end time and optional date flag. """

		start_time:dt.datetime
		end_time:dt.datetime
		baseline_date:dt.date = self.get_date(args)
		start_time, end_time = self.get_time_from_and_to(args, baseline_date)

		self._can_i_add_this(start_time=start_time, end_time=end_time, operation="add entry")

		if end_time == start_time:
			print("End time is identical to start time – did nothing.")
			return

		if not args.dry_run:
			self.dao.add_protocol_entry(start_time=start_time, end_time=end_time)

		# Expectation: Start and end lie on the same day
		print("Added a protocol entry from {} to {} {}".format(
			start_time.strftime(TIME_FORMAT),
			end_time.strftime(TIME_FORMAT),
			self._readable_d(start_time.date())
		))


	def _can_i_add_this(self, start_time:dt.datetime, end_time:dt.datetime, operation:str) -> None:
		""" Shared checks for valid start and end time of a run. Raises InvalidOperationWarning if not. """

		if end_time.date() != start_time.date():
			raise InvalidOperationWarning.cant(operation,
				"dates of start and end time differ\n"
				+ "Start date:          {}\n".format(start_time.strftime("%d.%m.%Y"))
				+ "Requested stop date: {}".format(end_time.strftime("%d.%m.%Y"))
			)

		if end_time < start_time:
			raise InvalidOperationWarning.cant(operation,
				"requested end time is before the start time {}".format(self._readable_dt(start_time)))

		if self.dao.has_entry(start_time=start_time, end_time=end_time):
			raise InvalidOperationWarning.cant(operation,
				"an existing protocol entry overlaps with the specified time")


	# pause #

	def pause(self, args) -> None:
		""" Add a pause based on the given arguments. Convenience function for stop + start. """

		pause_start:dt.datetime
		pause_end:dt.datetime
		pause_start, pause_end = self.get_time_from_and_to(args, dt.date.today())

		self._pause(pause_start=pause_start, pause_end=pause_end, dry_run=args.dry_run)


	def _pause(self, pause_start:dt.datetime, pause_end:dt.datetime, dry_run:bool):
		""" Add a pause based on the given times. """

		if not self.dao.run_active():
			raise InvalidOperationWarning.cant("add pause", "no run is currently active")

		if pause_start >= pause_end:
			raise InvalidOperationWarning.cant("add pause", "specified pause start needs to lie before the pause end")

		if pause_end > self._dt_now_stripped():
			raise InvalidOperationWarning.cant("add pause", "pause lies in the future")

		if dry_run:
			print("Would stop the current run at {} and restart work at {}".format(
				self._readable_dt(pause_start),
				self._readable_dt(pause_end)
			))
			return

		# Stop at the beginning of the pause, restart at the end of the pause
		self._stop(end_time=pause_start, dry_run=dry_run)
		self._start(start_time=pause_end, dry_run=dry_run)


	# cancel #

	def cancel(self, args) -> None:
		""" Cancels the current run. """

		if not self.dao.run_active():
			print("No active run")
		else:
			if not args.dry_run:
				self.dao.cancel_run()
			print("Run cancelled")


	# restart #

	def restart(self, args) -> None:
		""" Restarts the last run. """
		
		if self.dao.run_active():
			raise InvalidOperationWarning.cant("restart run", "a run is currently active")

		protocol:ProtocolMeta = self.dao.get_container(dt.date.today())
		records_today:List[Record] = protocol.get_entries()

		if not records_today:
			raise InvalidOperationWarning.cant("restart run", "no records stored for today")

		last_today:Record = records_today[-1]
		if not args.dry_run:
			protocol.remove(record=last_today)
			self.dao.update_info_file()

		print("Protocol entry {} removed. Restarting...".format(last_today.strf(TIME_FORMAT)))
		self._start(start_time=last_today.start, dry_run=args.dry_run)


	# status #

	def status(self, args) -> None:
		""" Print the current status. """

		today:dt.date = dt.date.today()
		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		minutes_protocol, minutes_active_run = self._total_minutes_worked_today()

		output:str

		if active_start is None:
			output = "Inactive"
		else:
			output = Color.color("Active", Color.BLUE) + " since {} ({})".format(
				self._readable_dt(active_start),
				self._timedelta_str(minutes_active_run)
			)

		if args.oneline:
			print(output)
			return

		total_minutes_worked = minutes_protocol + minutes_active_run
		output += "\n> " + self._timedelta_str(total_minutes_worked) + " worked until now – "
		if minutes_protocol > 0:
			num:int = len(self.dao.get_entries_date(today))
			output += "{} {} on record".format(num, "entry" if num == 1 else "entries")
		else:
			output += "nothing on record"

		new_section = lambda s: "\n\n{}:".format(s)
		new_section_line = lambda: "\n\t"

		# How many hours are we expected to work?
		output += new_section("Workday status")

		# Delta until (including) yesterday – a negative delta represents overtime
		delta_yesterday:float = self._minute_balance_up_to(day=today)
		minutes_expected:float = self._minutes_per_day(day=today)

		minutes_to_work:float = minutes_expected + delta_yesterday

		minutes_left_today:float = minutes_to_work - total_minutes_worked
		minutes_left_delta_str:str = self._timedelta_str(abs(minutes_left_today))

		output += new_section_line()

		if minutes_left_today <= 0:
			done_msg = "Done"
			if minutes_left_today < 0:
				done_msg += " (" + minutes_left_delta_str + " over)"
			output += Color.color(done_msg, Color.GREEN)
		else:
			output += "{} left (until {})".format(
				minutes_left_delta_str,
				(dt.datetime.now() + dt.timedelta(minutes=minutes_left_today)).strftime(TIME_FORMAT)
			)

			output += new_section_line() + "Week balance: "
			if delta_yesterday == 0:
				output += Color.color("On time", Color.GREEN)
			else:
				# _timedelta_str() only allows positive arguments
				time_str:str = self._timedelta_str(abs(delta_yesterday))
				if delta_yesterday > 0:
					output += Color.color(time_str + " undertime", Color.ORANGE)
				elif delta_yesterday < 0:
					output += Color.color(time_str + " overtime", Color.GREEN)

		if minutes_expected != 8.0 * 60:
			output += new_section_line()
			output += "Note: Reduced hour day (" + self._timedelta_str(minutes_expected) + ")"

		print(output)


	# hours #

	def hours(self, args):
		""" Print the hours worked until a specified time or related things. """

		today:dt.date = dt.date.today()
		minutes_logged, minutes_active_run = self._total_minutes_worked_today()
		total_minutes_worked = sum([minutes_logged, minutes_active_run])
		new_section = lambda: "\n> "

		output:str = "{} on record, {} active run".format(
			self._timedelta_str(minutes_logged), self._timedelta_str(minutes_active_run))

		# If get_start_time() returns None, no run is active. Then we assume we would start a run now.
		prospective_start:dt.datetime = self.dao.get_start_time() or self._dt_now_stripped()

		# Determine if a pause falls into the covered time frame:
		# 1) pause configured, and 2) pause starts within time frame
		autopause:Optional[Record] = None
		if self.configuration.autopause is not None:
			pause_start:dt.datetime
			pause_end:dt.datetime
			pause_start, pause_end = self.configuration.get_autopause_times_today()
			autopause = Record(start=pause_start, end=pause_end)

			# Ignore pause if requested by user
			if args.h_no_pause:
				autopause = None

		## Optional modes

		# Track if the autopause has been considered (pro tip: lists are mutable)
		autopause_considered:List[bool] = [False]

		if args.h_until:
			target:dt.datetime = self.resolve_time_argument(
				argument=args.h_until, baseline_date=today, rounding_mode=RoundingMode.UP)

			# Verify input correctness
			if target.date() < today or target < prospective_start:
				raise InvalidOperationWarning(
					"The target time supplied to --until needs to be after the (prospective) start time {}.".format(
						self._readable_dt(prospective_start)))

			output += new_section()
			output += self._get_hours_worked_until_msg(
				worked_minutes=total_minutes_worked,
				target_time=target,
				prospective_start=prospective_start,
				autopause=autopause,
				autopause_considered=autopause_considered # out
			)

		# Only continue if args.h_target is set and not 0
		if args.h_target:
			if args.h_target <= 0:
				raise InvalidOperationWarning("Invalid value supplied to --target; can only work positive hours.")

			output += new_section()
			output += self._get_target_end_time_msg(
				worked_minutes=total_minutes_worked,
				target_hours=args.h_target,
				prospective_start=prospective_start,
				autopause=autopause,
				autopause_considered=autopause_considered # out
			)

		# Calculate the remaining hours for a full workday (respecting the week balance)
		if args.h_workday:
			output += new_section()
			output += self._get_workday_end_time_msg(
				worked_minutes=total_minutes_worked,
				prospective_start=prospective_start,
				autopause=autopause,
				autopause_considered=autopause_considered # out
			)

		if args.h_balance:
			output += new_section()
			output += self._get_day_balance_msg(
				worked_minutes=total_minutes_worked,
				prospective_start=prospective_start,
				autopause=autopause,
				autopause_considered=autopause_considered # out
			)

		# Add a note if an autopause was added
		if autopause_considered[0]:
			pause_start_str, pause_end_str = self.configuration.get_autopause_times_strf(TIME_FORMAT)
			output += "\n * (assuming a pause from %s to %s)" % (pause_start_str, pause_end_str)

		print(output)


	def _get_hours_worked_until_msg(
		self, worked_minutes:float, target_time:dt.datetime, prospective_start:dt.datetime,
		autopause:Optional[Record], autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the worked hours at a given target time. """

		minutes_from_now:float = (target_time - self._dt_now_stripped()) / dt.timedelta(minutes=1)
		total_minutes:float = worked_minutes + minutes_from_now

		message_end:str = "."
		slot:Record = Record(start=prospective_start, end=target_time)
		if autopause and self._autopause_affects_slot(slot=slot, autopause=autopause):
			autopause_considered[0] = True
			total_minutes -= autopause.get_minutes()
			message_end = ".*"

		return "At target time {} you will have worked {}{}".format(
			target_time.strftime(TIME_FORMAT), self._timedelta_str(minutes=total_minutes), message_end)


	def _get_target_end_time_msg(
		self, worked_minutes:float, target_hours:float, prospective_start:dt.datetime,
		autopause:Optional[Record], autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the status towards a given time target. """

		target_minutes = target_hours * 60.0

		return self._get_end_time_msg(
			worked_minutes=worked_minutes,
			target_minutes=target_minutes,
			prospective_start=prospective_start,
			autopause=autopause,
			autopause_considered=autopause_considered, # out
			target_explainer="for a {} hour day".format(target_hours),
			completed_msg="Target of {} hours {}!".format(target_hours, Color.color("achieved", Color.GREEN))
		)


	def _get_workday_end_time_msg(
		self, worked_minutes:float, prospective_start:dt.datetime,
		autopause:Optional[Record], autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the end time for a full workday, respecting the current week balance. """

		minutes_today:float = self._minutes_per_day(day=dt.date.today())
		minute_balance_up_to_today:float = self._minute_balance_up_to(day=dt.date.today())
		target_minutes:float = minutes_today + minute_balance_up_to_today

		completed_msg:str = "Workday {}!".format(Color.color("finished", Color.GREEN))

		target_explainer:str
		timedelta_str:str = self._timedelta_str(abs(minute_balance_up_to_today))
		if minute_balance_up_to_today < 0:
			target_explainer = "to clear your overtime of " + timedelta_str
		elif minute_balance_up_to_today > 0:
			target_explainer = "to recover from your undertime of " + timedelta_str
		else:
			target_explainer = "for a full workday"

		return self._get_end_time_msg(
			worked_minutes=worked_minutes,
			target_minutes=target_minutes,
			prospective_start=prospective_start,
			autopause=autopause,
			autopause_considered=autopause_considered, # out
			target_explainer=target_explainer,
			completed_msg=completed_msg
		)


	def _get_end_time_msg(
		self, worked_minutes:float, target_minutes:float, prospective_start:dt.datetime,
		autopause:Optional[Record], autopause_considered:List[bool], # out
		target_explainer:str, completed_msg:str
	) -> str:
		"""
		Compute the end time for a day of the specified hours.
		Returns: None if target is achieved.
		"""

		delta_minutes:float = target_minutes - worked_minutes

		message_end:str = ""
		prospective_end:dt.datetime = self._dt_now_stripped() + dt.timedelta(minutes=delta_minutes)
		slot:Record = Record(start=prospective_start, end=prospective_end)
		if autopause and self._autopause_affects_slot(slot=slot, autopause=autopause):
			autopause_considered[0] = True
			prospective_end += dt.timedelta(minutes=autopause.get_minutes())
			message_end = "*"

		# End time has already been reached
		if prospective_end <= self._dt_now_stripped():
			return completed_msg + message_end

		# End time not yet reached

		message = "Work "
		if not self.dao.run_active():
			message += "from now "
		message += "until {} ".format(prospective_end.strftime(TIME_FORMAT))

		# Explainer, such as "for a 7 hour day"
		message += target_explainer.strip()
		message += "." + message_end

		return message


	def _get_day_balance_msg(
		self, worked_minutes:float, prospective_start:dt.datetime,
		autopause:Optional[Record], autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the week balance including the current workday,
		taking into account all worked hours. """

		minutes_to_work:float = self._minutes_per_day(day=dt.date.today()) + self._minute_balance_up_to(day=dt.date.today())
		remaining_minutes:float = minutes_to_work - worked_minutes

		message_end:str = ""
		prospective_end:dt.datetime = self._dt_now_stripped()
		slot:Record = Record(start=prospective_start, end=prospective_end)
		if autopause and self._autopause_affects_slot(slot=slot, autopause=autopause):
			autopause_considered[0] = True
			remaining_minutes += autopause.get_minutes()
			message_end = "*"

		message = "Current balance: "
		timedelta_str:str = self._timedelta_str(abs(remaining_minutes))

		if remaining_minutes < 0:
			message += timedelta_str + " overtime"
		elif remaining_minutes > 0:
			message += timedelta_str + " remaining"
		else:
			message += "+/- 0"

		message += message_end

		return message


	# list #

	def list_entries(self, args) -> None:
		""" List protocol entries. """

		selected_days:List[dt.date]

		if args.period:
			period_start, period_end = [self.resolve_date_argument(x) for x in args.period]
			selected_days = self._get_period(period_start=period_start, period_end=period_end)
		elif args.month:
			selected_days = self._containing_month(day=dt.date.today())
		elif args.week:
			selected_days = self._containing_week(day=dt.date.today())
		elif args.day:
			try:
				day_day = self.resolve_day_argument(argument=args.day)
			except ValueError:
				raise InvalidOperationWarning.cant("list day", "given input " + args.day + " does not match anything")
			selected_days = [day_day]
		# Default: args.date
		else:
			date_day:dt.date = self.get_date(args)
			selected_days = [date_day]

		self._list(days=selected_days, list_empty=args.list_empty, include_active=args.include_active)


	def _list(self, days:List[dt.date], list_empty:bool, include_active:bool) -> None:
		""" Print the given list of dates. For more than one date: Print a summary. """

		if not days:
			raise ValueError("At least one element is required")

		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		active_run:Optional[Record] = None
		if active_start is not None and include_active:
			if active_start.date() not in days:
				raise InvalidOperationWarning.cant("list the active run", because="the selected period doesn't cover it")
			active_run = Record(active_start, self._dt_now_stripped())

		output:List[str] = []

		total_number_of_records:int = 0
		total_minutes_worked:float = 0.0
		for day in days:
			records:List[Record] = self.dao.get_entries_date(day)

			includes_active_run:bool = False
			if active_run is not None and active_run.start.date() == day:
				records.append(active_run)
				includes_active_run = True

			if len(records) == 0 and not list_empty:
				continue

			output_lines = self._evaluate_day(
				day=day,
				records=records,
				includes_active_run=includes_active_run
			)
			total_number_of_records += len(records)
			output.extend(output_lines)
			output.append("")
			total_minutes_worked += self._minutes_logged_on(day)

		# Add info if no result (when omitting empty records)
		if not output:
			output.append("No records found")
		# Add summary if more than one element
		elif len(days) > 1:
			output.append(Color.bold("Total: {} records, {} worked".format(
				total_number_of_records, self._timedelta_str(total_minutes_worked))))
		else:
			output = output[:-1]

		for line in output:
			print(line)


	def _evaluate_day(
		self, day:dt.date, records:List[Record], includes_active_run:bool = False
	) -> List[str]:
		"""
		Produce a list of output strings describing the records stored on the given day.
		Return the output list as well as the number of records.

		includes_active_run : If True, the last given record will be treated as an "active run"
		"""

		result:List[str] = []
		result.append("{: <3}, {}: {} records".format(
			day.strftime("%a"), day.strftime("%d.%m."), len(records)))

		total_minutes:float = 0.0

		for record in records:
			minutes:float = record.get_minutes()
			total_minutes += minutes
			result.append("{} | {}".format(
				record.strf(TIME_FORMAT),
				self._timedelta_str(minutes)
			))

		if includes_active_run:
			active_run:Record = records[-1]
			result[-1] = "{} – now   | {} {}".format(
				active_run.start.strftime(TIME_FORMAT),
				self._timedelta_str(active_run.get_minutes()),
				Color.color("(active run)", Color.BLUE)
			)

		if len(records) > 0:
			result[0] = Color.bold(result[0])
			result.append(" " * 13 + " = {}".format(self._timedelta_str(minutes=total_minutes)))

		return result


	# day #

	def day(self, args) -> None:
		""" List the current day, including the active run. """
		self._list([dt.date.today()], list_empty=True, include_active=True)


	# edit + remove #

	def edit(self, args) -> None:
		""" Edit protocol entries. Currently supports changing the time. """

		selection = self._start_manipulation_mode(args, "edit")
		if not selection:
			return

		protocol:ProtocolMeta
		selected_records:List[Record]
		protocol, selected_records = selection

		edited:int = 0

		for record in selected_records:
			print("Selected record: " + record.strf(TIME_FORMAT))

			new_start:dt.datetime = self._new_time_or_not(time_name="start", old_val=record.start)
			new_end:dt.datetime = self._new_time_or_not(time_name="end", old_val=record.end)
			new_record:Record = Record(start=new_start, end=new_end)

			if new_record == record:
				print("Unchanged")
				continue

			user_choice = input("Change\n\t{}\nto\n\t{}\n? [Y/n]\n".format(
				record.strf(TIME_FORMAT),
				new_record.strf(TIME_FORMAT))
			)
			if user_choice.lower() == "y":
				protocol.replace(record=record, new_record=new_record)
				edited += 1
				print("Done")
			else:
				print("Skipped")

		self._end_manipulation_mode(num_edited=edited, verb="edited")


	def _new_time_or_not(self, time_name:str, old_val:dt.datetime) -> dt.datetime:
		""" User interaction: Ask for a new time (or no change). """
		user_choice = input("Enter a new " + time_name + " time (\"\" to leave unchanged):\n")
		if user_choice == "":
			return old_val
		else:
			return self.resolve_time_argument(
				argument=user_choice, baseline_date=old_val.date(), rounding_mode=RoundingMode.NONE)


	def remove(self, args) -> None:
		""" Remove protocol entries. """

		selection = self._start_manipulation_mode(args, "remove")
		if not selection:
			return

		protocol:ProtocolMeta
		selected_records:List[Record]
		protocol, selected_records = selection

		for record in selected_records:
			protocol.remove(record)

		self._end_manipulation_mode(num_edited=len(selected_records), verb="removed")


	def _start_manipulation_mode(self, args, verb:str) -> Optional[Tuple[ProtocolMeta, List[Record]]]:
		""" Common functionality for both manipulation modes. """

		date:dt.date = self.get_date(args)
		protocol:ProtocolMeta = self.dao.get_container(date=date)
		records:List[Record] = protocol.get_entries()
		date_readable:str = self._readable_d(date)

		if not records:
			print("No entries on selected date: " + date_readable)
			return None

		print(verb.capitalize() + " mode – " + date_readable)

		all_indices:List[int] = list(range(len(records)))
		zipped_records:Dict[int, Record] = { i : r for (i, r) in zip(all_indices, records) }

		print()
		for i, record in zipped_records.items():
			print("[{}] {}".format(i, record.strf(TIME_FORMAT)))
		print()

		user_choice:str = ""
		while user_choice not in ["all"] + [str(i) for i in all_indices]:
			user_choice = input("Which element? Enter an index [{}..{}] or \"all\":\n".format(
				0, len(records) - 1))

		selected_indices:List[int] = []
		if user_choice == "all":
			selected_indices = all_indices
		else:
			selected_indices = [int(user_choice)]

		return protocol, [zipped_records[i] for i in selected_indices]


	def _end_manipulation_mode(self, num_edited:int, verb:str) -> None:
		""" Print result message, update info hash. """

		print(verb.capitalize() + " {} record{}".format(num_edited, "s" if num_edited != 1 else ""))

		# Only update the info hash if we actually changed something (double-check)
		if num_edited > 0:
			self.dao.update_info_file()


	# rehash #

	def rehash(self, args) -> None:
		""" Recompute the info file hash (after reconfirming). """

		userSays:str = input("Do you really want to update the info file? This will validate all possibly erroneous manual edits! [y/N]\n")
		if userSays.lower() in "yj":
			self.dao.update_info_file()
			print("Hash updated")
		else:
			print("Cancelled")


	# see #

	def see(self, args) -> None:
		""" See properties of the log. """

		if args.s_target == "dir":
			print("Protocol directory: {}".format(self.dao.protocol_directory))
		elif args.s_target == "holidays":
			for d, h in self.configuration.reduced_hour_days.items():
				h_string = "(" + str(h) + " hours)" if h else ""
				print("{} {}".format(d.strftime(DATE_FORMAT), h_string))
		elif args.s_target == "autopause":
			if self.configuration.autopause is None:
				print("No autopause")
			else:
				print("%s – %s" % self.configuration.get_autopause_times_strf(TIME_FORMAT))
		# When adding a new option, make sure to update the "choices" of the ArgumentParser!
		else:
			raise NotImplementedError("Target {} unknown".format(args.s_target))


	def rc(self, args) -> None:
		""" Interact with the RC file. """

		if args.create:
			try:
				RC.create_rc_file()
			except FileExistsError:
				raise InvalidOperationWarning.cant("create RC file", "file already exists")
		else:
			print("RC file path: {}".format(RC.path()))


	### Shared functionality ###


	def _readable_dt(self, date_and_time:dt.datetime) -> str:
		""" Convert the given datetime.datetime to a human readable string with the time and day. """

		result:str = date_and_time.strftime(TIME_FORMAT)
		result += " " + self._readable_d(date_and_time.date())

		return result


	def _readable_d(self, date:dt.date) -> str:
		""" Convert the given datetime.date to a human readable string with the day. """

		if date == dt.date.today():
			return "today"
		elif date == (dt.date.today() + dt.timedelta(days=1)):
			return "tomorrow"
		elif date == (dt.date.today() - dt.timedelta(days=1)):
			return "yesterday"
		else:
			return "on " + date.strftime(DATE_FORMAT_FULL)


	def _minutes_logged_on(self, requested_date:dt.date) -> float:
		""" Return the minutes logged on the requested date. """
		the_days_records:List[Record] = self.dao.get_entries_date(requested_date)
		return self._minutes_worked(the_days_records)


	def _minutes_worked(self, records:List[Record]) -> float:
		""" Return the summed up work times contained in the given records. """
		return sum([r.get_minutes() for r in records])


	def _minutes_active_run(self) -> float:
		""" Return the minutes the current run has been active. Raises if no run is active. """

		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		if active_start is None:
			raise RuntimeError("No active run – can't calculate minutes!")

		return util.minutes_difference(start=active_start, end=self._dt_now_stripped())


	def _total_minutes_worked_today(self) -> Tuple[float, float]:
		"""
		Return the total minutes worked until now.
		Includes all of today's protocol entries, as well as the current run (if active).
		"""

		minutes_protocol = self._minutes_logged_on(requested_date=dt.date.today())
		minutes_active_run:float = 0.0

		if self.dao.run_active():
			minutes_active_run = self._minutes_active_run()

		return minutes_protocol, minutes_active_run


	def _total_pauses_today(self) -> float:
		"""
		Return the pauses today, in minutes.
		Sums up all gaps between protocol entries, also taking into account the active run.
		"""

		records:List[Record] = self.dao.get_entries_date(dt.date.today())

		# If a run is active, it is added as a theoretical entry
		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		if active_start is not None:
			records.append(Record(start=active_start, end=active_start + dt.timedelta(minutes=1)))

		return self._total_pauses(records=records)


	def _total_pauses(self, records:List[Record]) -> float:
		""" Return the sum of all gaps between protocol entries. """

		if len(records) <= 1:
			return 0.0

		pauses:float = 0.0
		last_end:dt.datetime = records[0].end
		for r in records[1:]:
			pauses += util.minutes_difference(start=last_end, end=r.start)
			last_end = r.end

		return pauses


	def _timedelta_str(self, minutes:float) -> str:
		"""
		Return a string representing the minutes (e.g. 150.0) as HH:MM (e.g. 2 h 30 m).
		 minutes : Positive-valued number of minutes to translate.
		"""

		if minutes < 0:
			raise ValueError("Timedelta can only be computed for positive minute values.")

		only_hours:int = int(minutes // 60)
		only_minutes:int = int(minutes % 60)
		# Handle the corner case of both rounding down to zero; happens for inputs 0, m < 1
		if only_hours + only_minutes == 0:
			return "0 m"

		hour_part:str = "" if only_hours == 0 else "{} h".format(only_hours)
		minute_part:str = "" if only_minutes == 0 else "{} m".format(only_minutes)

		return "{} {}".format(hour_part, minute_part).strip()


	def _timedelta_str_signed(self, minutes:float) -> str:
		""" Return a timedelta string with sign. Allows negative values. """

		result = ""
		if minutes > 0:
			result = "+ "
		elif minutes < 0:
			result = "- "
		result += self._timedelta_str(abs(minutes))
		return result


	def _minutes_per_days(self, days:List[dt.date]) -> List[Tuple[dt.date, float]]:
		""" Return a list of the minutes to work on each day. """

		result:List[Tuple[dt.date, float]] = []
		normal_hours:List[float] = [8.0] * 5 + [0.0] * 2

		for i, day in zip(range(7), days):
			hours = normal_hours[i]
			if day in self.configuration.reduced_hour_days:
				hours = self.configuration.reduced_hour_days[day]
			result.append((day, hours * 60.0))

		return result


	def _minutes_per_day(self, day:dt.date) -> float:
		""" Return the minutes to work on the given day. """

		mins_per_days = self._minutes_per_days(days=[day])[0]
		_, minutes = mins_per_days
		return minutes


	def _minute_balance(self, week:List[dt.date]) -> float:
		"""
		Return the minute balance for the given days.
		Negative delta = Overtime
		 week : The list may be shorter than seven elements; then only the first len(week) days will be assumed.
		"""

		if len(week) > 7:
			raise ValueError("A week has no more than seven days.")

		deltas:List[float] = []

		for day, minutes_expected in self._minutes_per_days(days=week):
			minutes_logged:float = self._minutes_logged_on(requested_date=day)
			deltas.append(minutes_expected - minutes_logged)

		return sum(deltas)


	def _minute_balance_up_to(self, day:dt.date) -> float:
		"""
		Return the minute balance for all days in the given day's week, excluding itself.
		Correctly handles Monday and Sunday.
		 see: `_minute_balance()`
		"""

		week:List[dt.date] = self._containing_week(day=day)
		week_up_to:List[dt.date] = week[:week.index(day)]

		return self._minute_balance(week=week_up_to)


	### Convenience functions ###


	def _dt_now_stripped(self) -> dt.datetime:
		""" Return the current time, with seconds and microseconds set to 0. """
		return dt.datetime.now().replace(second=0, microsecond=0)


	def _containing_week(self, day:dt.date) -> List[dt.date]:
		""" Return the week that contains the given day. """

		# The weekday is a 0-6 number for Mon-Sun
		wd:int = day.weekday()
		monday:dt.date = day - dt.timedelta(days=wd)
		friday:dt.date = monday + dt.timedelta(days=6)
		week:List[dt.date] = self._get_period(period_start=monday, period_end=friday)

		if day not in week:
			raise RuntimeError("Invalid week calculated")

		return week


	def _containing_month(self, day:dt.date) -> List[dt.date]:
		""" Return the month that contains the given day. """

		first:dt.date = day.replace(day=1)
		date_next_month:dt.date = first + dt.timedelta(days=32) # Get a day from the following month
		last = date_next_month - dt.timedelta(days=date_next_month.day) # 7th - 7 = last of month before

		return self._get_period(period_start=first, period_end=last)


	def _get_period(self, period_start:dt.date, period_end:dt.date) -> List[dt.date]:
		""" Return a period defined by two dates. Order of start and end does not influence the result. """

		period_ends:List[dt.date] = sorted([period_start, period_end])
		start_day, end_day = period_ends

		period:List[dt.date] = []
		iterated_day = start_day
		while iterated_day <= end_day:
			period.append(iterated_day)
			iterated_day += dt.timedelta(days=1)

		return period


### Other classes ###


class Color(object):
	""" See https://en.wikipedia.org/wiki/ANSI_escape_code#8-bit """

	BLUE = 27
	GREEN = 34
	ORANGE = 202
	RED = 9

	@staticmethod
	def color(text:str, clr_code:int, bg:bool = False) -> str:
		fg_bg_code = "38" if not bg else "48"
		return Color._format(text=text, format_code="{};5;{}".format(fg_bg_code, clr_code))

	@staticmethod
	def bold(text:str) -> str:
		return Color._format(text=text, format_code="1")

	@staticmethod
	def _format(text:str, format_code:str) -> str:
		return "\x1b[{}m{}\x1b[0m".format(format_code, text)


class InvalidOperationWarning(Warning):
	pass

	@staticmethod
	def cant(do:str, because:str):
		return InvalidOperationWarning("Can't {} – {}!".format(do, because))


### Main program trigger ###

if __name__ == "__main__":
	try:
		Work().main()
	except KeyboardInterrupt:
		print("Cancelled")
		sys.exit(130)
