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

from dao import util
from dao.container import Record
from dao.work_dao import WorkDao
from dao.rc_dao import RC


VERSION = 0.60
NAME = "work"

# Directories
PREFIX = "~/.local/share"
DIRECTORY = os.path.join(PREFIX, "work")
DIRECTORY_DEBUG = os.path.join(PREFIX, "debug", "work")

# Formats
TIME_FORMAT_READABLE = "%H:%M"
DATE_FORMAT_READABLE = "%A, %d.%m.%Y"
TIME_FORMAT_READABLE_FULL = TIME_FORMAT_READABLE + " on " + DATE_FORMAT_READABLE

# Commands
START_NAMES =  ["start",  "1"]
STOP_NAMES =   ["stop",   "0"]
CANCEL_NAMES = ["cancel", "c"]
PAUSE_NAMES =  ["pause",  "p"]
ADD_NAMES =    ["add",    "a"]
STATUS_NAMES = ["status", "s"]
HOURS_NAMES =  ["hours",  "h"]
LIST_NAMES =   ["list", "ls", "l"]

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


	def main(self) -> None:
		parser = argparse.ArgumentParser(prog=NAME)
		parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))
		parser.add_argument("--debug", "-d", action="store_true")
		parser.add_argument("--dry-run", "-y", action="store_true", dest="dry_run")

		modes = parser.add_subparsers(title="modes", dest="mode")

		# Shared help texts
		date_help_text = "Either a date (such as \"12.\", \"1.1.\" or \"5.09.19\"), or either \"today\" or \"yesterday\"."
		time_help_text = "Either a time (such as \"1:20\" / \"12:1\") or \"now\" for now (rounded)."

		# SINGLE TIME modes

		start_mode = modes.add_parser(START_NAMES[0], aliases=START_NAMES, help="Start the protocol")
		start_mode.set_defaults(func=self.start)

		stop_mode = modes.add_parser(STOP_NAMES[0], aliases=STOP_NAMES, help="Stop the protocol")
		stop_mode.set_defaults(func=self.stop)

		# start / stop have a single time argument
		for single_time_mode in [start_mode, stop_mode]:
			single_time_mode.add_argument("time", metavar="TIME", help=time_help_text)

		# DOUBLE TIME modes

		add_mode = modes.add_parser(ADD_NAMES[0], aliases=ADD_NAMES, help="Add a protocol entry")
		add_mode.set_defaults(func=self.add)
		add_mode.add_argument("--on", "-o", dest="date", metavar="DATE", help=date_help_text)

		pause_mode = modes.add_parser(PAUSE_NAMES[0], aliases=PAUSE_NAMES, help="Conveniently add a pause.")
		pause_mode.set_defaults(func=self.pause)

		# add / pause have two time arguments
		for double_time_mode in [add_mode, pause_mode]:
			double_time_mode.add_argument("time_from", metavar="TIME", help="Start time. " + time_help_text)
			double_time_mode.add_argument("time_to", metavar="TIME", help="End time. " + time_help_text)

		# STATE dependent modes

		cancel_mode = modes.add_parser(CANCEL_NAMES[0], aliases=CANCEL_NAMES, help="Cancel the current run")
		cancel_mode.set_defaults(func=self.cancel)

		status_mode = modes.add_parser(STATUS_NAMES[0], aliases=STATUS_NAMES, help="Print the current status")
		status_mode.set_defaults(func=self.status)
		status_mode.add_argument("--oneline", "-o", action="store_true", help="Print status in one line.")

		hours_mode = modes.add_parser(HOURS_NAMES[0], aliases=HOURS_NAMES, help="Print the hours worked")
		hours_mode.set_defaults(func=self.hours)
		hours_mode.add_argument("--until", "-u", metavar="TIME", dest="h_until",
			help="Also show the hours that will have been worked at the given time.")
		hours_target = hours_mode.add_mutually_exclusive_group()
		target_arg_help_text_stub = "Also show the end time for "
		hours_target.add_argument("--target", "-t", dest="h_target", type=int,
			help=target_arg_help_text_stub + "a work day of the specified length")
		hours_target.add_argument("--eight", "-8", action="store_const", dest="h_target", const=8,
			help=target_arg_help_text_stub + "an 8 hour day (equivalent to --target 8).")

		# PROTOCOL interaction modes

		list_mode = modes.add_parser(LIST_NAMES[0], aliases=LIST_NAMES, help="List protocol entries")
		list_mode.set_defaults(func=self.list_entries)
		list_mode_modes = list_mode.add_mutually_exclusive_group()
		list_mode_modes.add_argument("--date", "-d", metavar="DATE", help="Default. " + date_help_text)
		list_mode_modes.add_argument("--week", "-w", action="store_true", help="List the current week.")

		# MAINTENANCE modes

		rehash_mode = modes.add_parser(REHASH_NAME, help="Recompute the info file after manual edits.")
		rehash_mode.set_defaults(func=self.rehash)

		see_mode = modes.add_parser(SEE_NAME, help="See protocol info")
		see_mode.set_defaults(func=self.see)
		see_mode.add_argument("s_target", choices=["dir"], help="What to see")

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
			# Connect DAO
			work_dir = DIRECTORY
			if args.debug:
				work_dir = DIRECTORY_DEBUG
			self.dao = WorkDao(work_dir)

			if args.mode != RC_NAME:
				# Load configuration
				self.configuration = RC.load_rc()
				self.verify_configuration()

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

		# Forgot to stop a run
		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		if active_start is not None and active_start.date() != dt.date.today():
			print("Invalid state detected! A run started at {} is still active.\n".format(self._readable_dt(active_start)))
			# Read input, strip and lower
			user_says:str = input(
				"To add to protocol, enter an end time (%H:%M). Cancel the run with \"cancel\", abort with \"abort\":\n"
			).strip().lower()
			if user_says == "abort":
				print("Aborted")
				sys.exit(1)
			if user_says.strip() == "cancel":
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
		Currently only checks for reduced hour days.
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
		- --on YY       : Parse specified date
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
			raise ValueError("String given to --on invalid; see --help")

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
		return RoundingMode.DOWN if args.mode in START_NAMES else RoundingMode.UP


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

		if start_time > dt.datetime.now():
			raise InvalidOperationWarning.cant("start protocol", "starting time may not be in the future")

		if not dry_run:
			self.dao.start_run(start_time)

		print("Started work at {}".format(self._readable_dt(start_time)))


	# stop #

	def stop(self, args) -> None:
		""" Stop the protocol based on the given arguments. """
		end_time:dt.datetime = self.get_single_time(args)
		self._stop(end_time, args.dry_run)


	def _stop(self, end_time:dt.datetime, dry_run:bool = False) -> None:
		""" Stop the protocol with the given end time. """

		start_time:Optional[dt.datetime] = self.dao.get_start_time()

		if start_time is None:
			raise InvalidOperationWarning.cant("stop protocol", "no run is currently active")

		if end_time < start_time:
			raise InvalidOperationWarning.cant(
				"stop protocol", "requested end time is before the start time {}".format(
					self._readable_dt(start_time)))

		if end_time.date() != dt.date.today():
			raise InvalidOperationWarning.cant("stop protocol", "the end time needs to be today")

		if end_time.date() != start_time.date():
			raise InvalidOperationWarning.cant("stop protocol", "dates of start and end time differ!\n"
				+ "Start date:          {}\n".format(start_time.strftime("%d.%m.%Y"))
				+ "Requested stop date: {}".format(end_time.strftime("%d.%m.%Y"))
			)

		if self.dao.has_entry(start_time=start_time, end_time=end_time):
			raise InvalidOperationWarning.cant("stop protocol", "an existing protocol entry overlaps with the specified time")

		if end_time == start_time:
			self.dao.cancel_run()
			print("End time is identical to start time – run cancelled.")
			return

		# Preconditions met: Run can be stopped.
		if not dry_run:
			self.dao.stop_run(end_time)

		print("Stopped work at {}".format(self._readable_dt(end_time)))


	# add #

	def add(self, args) -> None:
		""" Add a protocol entry consisting of start time, end time and optional date flag. """

		start_time:dt.datetime
		end_time:dt.datetime
		baseline_date:dt.date = self.get_date(args)
		start_time, end_time = self.get_time_from_and_to(args, baseline_date)

		if self.dao.has_entry(start_time=start_time, end_time=end_time):
			raise InvalidOperationWarning.cant("add entry", "an existing protocol entry overlaps with the specified time")

		if not args.dry_run:
			self.dao.add_protocol_entry(start_time=start_time, end_time=end_time)

		print("Added a protocol entry from {} to {}".format(
			self._readable_dt(start_time),
			self._readable_dt(end_time)
		))


	# pause #

	def pause(self, args) -> None:
		""" Add a pause. Convenience function for stop + start. """

		if not self.dao.run_active():
			raise InvalidOperationWarning.cant("add pause", "no run is currently active")

		end_time:dt.datetime
		start_time:dt.datetime
		# Stop at the beginning of the pause, restart at the end of the pause
		end_time, start_time = self.get_time_from_and_to(args, dt.date.today())

		if end_time >= start_time:
			raise InvalidOperationWarning.cant("add pause", "specified pause start needs to lie before the pause end")

		if args.dry_run:
			print("Would stop the current run at {} and restart work at {}".format(
				self._readable_dt(end_time),
				self._readable_dt(start_time)
			))
			return

		self._stop(end_time=end_time, dry_run=args.dry_run)
		self._start(start_time=start_time, dry_run=args.dry_run)


	# cancel #

	def cancel(self, args) -> None:
		""" Cancels the current run. """

		if not self.dao.run_active():
			print("No active run")
		else:
			if not args.dry_run:
				self.dao.cancel_run()
			print("Run cancelled")


	# status #

	def status(self, args) -> None:
		""" Print the current status. """

		today:dt.date = dt.date.today()
		active_start:Optional[dt.datetime] = self.dao.get_start_time()
		minutes_protocol = self._minutes_logged_on(requested_date=today)

		output:str

		if active_start is None:
			output = "Inactive"
		else:
			minutes_active_run:float = self._minutes_active_run()
			output = Color.color("Active", Color.BLUE) + " since {} ({})".format(
				self._readable_dt(active_start),
				self._timedelta_str(minutes_active_run)
			)

		if args.oneline:
			print(output)
			return

		new_section = lambda s: "\n\n{}:".format(s)
		section_content = lambda s: "\n\t{}".format(s)

		# What protocol entries are stored today?
		output += new_section("Protocol today")

		if minutes_protocol > 0:
			entries_today:List[Record] = self.dao.get_entries_date(today)
			output += section_content("{} entries with a total of {} on record".format(
				len(entries_today), self._timedelta_str(self._minutes_worked(entries_today))))
		else:
			output += section_content("Nothing on record")

		# How many hours are we behind this week?
		output += new_section("Week balance")

		# Delta until (including) yesterday
		full_delta:float = self._minute_balance_up_to(today)
		minutes_expected_today:float = self._minutes_per_day()[today.weekday()]

		# A negative delta represents overtime
		if full_delta == 0:
			output += section_content("On time")
		else:
			output += section_content("Currently ")
			if full_delta > 0:
				output += Color.color(self._timedelta_str(full_delta) + " behind", Color.ORANGE)
			else:
				# _timedelta_str() only allows positive arguments
				full_delta = abs(full_delta)
				output += Color.color(self._timedelta_str(full_delta) + " ahead", Color.GREEN)

			output += (" – work {} today to get back to +/- 0.".format(
				self._timedelta_str(minutes_expected_today + full_delta)))

		print(output)


	# hours #

	def hours(self, args) -> None:
		""" Print the hours worked. """

		today:dt.date = dt.date.today()
		run_active = self.dao.run_active()

		minutes_protocol = self._minutes_logged_on(requested_date=today)
		minutes_active_run:float = 0.0
		if run_active:
			minutes_active_run = self._minutes_active_run()
		total_minutes = minutes_protocol + minutes_active_run

		message = "{} {} (".format(self._timedelta_str(total_minutes), self._readable_d(today))

		if run_active:
			message += "{} on record + {} current run)".format(
				self._timedelta_str(minutes_protocol), self._timedelta_str(minutes_active_run))
		else:
			message += "no run active)"

		sub_mode_prefix = lambda x: "\n  [{}] ".format(x)

		if args.h_until:
			target:dt.datetime = self.resolve_time_argument(
				argument=args.h_until, baseline_date=today, rounding_mode=RoundingMode.UP)

			# If get_start_time() returns None, no run is active. Then we assume we would start a run now.
			prospective_start = self.dao.get_start_time() or self._dt_now_stripped()

			# Verify input correctness
			if target.date() < today or target < prospective_start:
				raise InvalidOperationWarning(
					"The target time supplied to --until needs to be after the (prospective) start time {}.".format(
						self._readable_dt(prospective_start)))

			message += (sub_mode_prefix("Until")
				+ self._get_hours_worked_until_msg(worked_minutes=total_minutes, target=target))

		# Only continue if args.h_target is not None and not 0
		if args.h_target:
			message += (sub_mode_prefix("Target")
				+ self._get_target_status_msg(worked_minutes=total_minutes, target_hours=args.h_target))

		print(message)


	def _get_hours_worked_until_msg(self, worked_minutes:float, target:dt.datetime) -> str:
		""" Compute and stringify the worked hours at a given target time. """

		minutes_from_now:float = (target - self._dt_now_stripped()) / dt.timedelta(minutes=1)
		total_minutes:float = worked_minutes + minutes_from_now

		return "At target time {} you will have worked {}.".format(
			target.strftime(TIME_FORMAT_READABLE), self._timedelta_str(minutes=total_minutes))


	def _get_target_status_msg(self, worked_minutes:float, target_hours:float) -> str:
		""" Compute and stringify the status towards a given time target. """

		target_minutes:float = target_hours * 60.0
		delta_minutes:float = target_minutes - worked_minutes

		if delta_minutes <= 0:
			return "Target of {} hours {}!".format(target_hours, Color.color("achieved", Color.GREEN))

		prospective_end:dt.datetime = self._dt_now_stripped() + dt.timedelta(minutes = delta_minutes)

		message = "Work "
		if not self.dao.run_active():
			message += "from now "

		message += "until {} for an {} hour day.".format(prospective_end.strftime("%H:%M"), target_hours)
		return message


	# list #

	def list_entries(self, args) -> None:
		""" List protocol entries. """

		output:List[str] = []

		if args.week:
			week:List[dt.date] = self._containing_week(day=dt.date.today())
			total_number_of_entries:int = 0
			total_minutes_worked:float = 0.0
			for day in week:
				entries, number_of_entries = self._list_day(day=day)
				total_number_of_entries += number_of_entries
				output.extend(entries)
				output.append("")
				total_minutes_worked += self._minutes_logged_on(day)

			# Add week summary
			output.append(Color.bold("Week: {} entries, {} worked".format(
				total_number_of_entries, self._timedelta_str(total_minutes_worked))))
		# Default: args.date
		else:
			list_day:dt.date = self.get_date(args)
			output, _ = self._list_day(day=list_day)

		for line in output:
			print(line)


	def _list_day(self, day:dt.date) -> Tuple[List[str], int]:
		""" Produce a list of output strings describing the entries stored on the given day. """

		entries:List[Record] = self.dao.get_entries_date(day)
		result = []

		result.append("{: <3}, {}: {} entries".format(
			day.strftime("%a"), day.strftime("%d.%m."), len(entries)))

		total_minutes:float = 0.0

		for record in entries:
			minutes:float = record.get_minutes()
			total_minutes += minutes
			result.append("{} – {} | {}".format(
				record.start.strftime(TIME_FORMAT_READABLE),
				record.end.strftime(TIME_FORMAT_READABLE),
				self._timedelta_str(minutes)
			))

		if len(entries) > 0:
			result[0] = Color.bold(result[0])
			result.append(" " * 13 + " = {}".format(self._timedelta_str(minutes=total_minutes)))

		return result, len(entries)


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

		result:str = date_and_time.strftime(TIME_FORMAT_READABLE)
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
			return "on " + date.strftime(DATE_FORMAT_READABLE)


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


	def _timedelta_str(self, minutes:float) -> str:
		"""
		Return a string representing the minutes (e.g. 150.0) as HH:MM (e.g. 2 h 30 m).
		 minutes : Positive-valued number of minutes to translate.
		"""

		if minutes < 0:
			raise ValueError("Timedelta can only be computed for positive minute values.")
		elif minutes == 0:
			return "0 m"

		only_hours:int = int(minutes // 60)
		only_minutes:int = int(minutes % 60)
		hour_part:str = "" if only_hours == 0 else "{} h".format(only_hours)
		minute_part:str = "" if only_minutes == 0 else "{} m".format(only_minutes)

		return "{} {}".format(hour_part, minute_part).strip()


	def _minutes_per_day(self) -> List[float]:
		""" Return a list of the minutes to work on each day. """
		return [8.0 * 60.0] * 5 + [0.0] * 2


	def _minute_balance(self, week:List[dt.date]) -> float:
		"""
		Return the minute balance for the given days.
		Negative delta = Overtime
		 week : The list may be shorter than seven elements; then only the first len(week) days will be assumed.
		"""

		if len(week) > 7:
			raise ValueError("A week has no more than seven days.")

		deltas:List[float] = []

		for day, minutes_expected in zip(week, self._minutes_per_day()):
			minutes_logged:float = self._minutes_logged_on(requested_date=day)
			deltas.append(minutes_expected - minutes_logged)

		return sum(deltas)


	def _minute_balance_up_to(self, day:dt.date) -> float:
		"""
		Return the minute balance for all days in the given day's week, excluding itself.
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
		week:List[dt.date] = [monday + dt.timedelta(days=i) for i in range(7)]

		if day not in week:
			raise RuntimeError("Invalid week calculated")

		return week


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
	Work().main()
