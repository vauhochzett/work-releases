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

from dao.work_dao import WorkDao


VERSION = 0.5

# Formats
TIME_FORMAT_READABLE = "%H:%M"
DATE_FORMAT_READABLE = "%A, %d.%m.%Y"
TIME_FORMAT_READABLE_FULL = TIME_FORMAT_READABLE + " on " + DATE_FORMAT_READABLE

# Commands
START_NAMES =  ["start",  "1"]
STOP_NAMES =   ["stop",   "0"]
ADD_NAMES =    ["add",    "a"]
CANCEL_NAMES = ["cancel", "c"]
PAUSE_NAMES =  ["pause",  "p"]
STATUS_NAMES = ["status", "s"]
HOURS_NAMES =  ["hours",  "h"]

REHASH_NAME =   "rehash"
SEE_NAME    =   "see"
MAINTENANCE_NAMES = [REHASH_NAME, SEE_NAME]


class RoundingMode(Enum):
	NONE = 0
	DOWN = 1
	UP = 2


class Work(object):

	def __init__(self):
		self.dao = WorkDao("~/.work")


	def main(self) -> None:
		parser = argparse.ArgumentParser(prog="work")
		parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))
		parser.add_argument("--debug", "-d", action="store_true")
		parser.add_argument("--dry-run", "-y", action="store_true", dest="dry_run")

		modes = parser.add_subparsers(title="modes", dest="mode")

		# SINGLE TIME modes

		start_mode = modes.add_parser(START_NAMES[0], aliases=START_NAMES, help="Start the protocol")
		start_mode.set_defaults(func=self.start)

		stop_mode = modes.add_parser(STOP_NAMES[0], aliases=STOP_NAMES, help="Stop the protocol")
		stop_mode.set_defaults(func=self.stop)

		time_arg_help_text = "Either a time (such as \"1:20\" / \"12:1\") or \"now\" for now (rounded)."

		# start / stop have a single time argument
		for single_time_mode in [start_mode, stop_mode]:
			single_time_mode.add_argument("time", metavar="TIME", help=time_arg_help_text)

		# DOUBLE TIME modes

		add_mode = modes.add_parser(ADD_NAMES[0], aliases=ADD_NAMES, help="Add a protocol entry")
		add_mode.set_defaults(func=self.add)

		pause_mode = modes.add_parser(PAUSE_NAMES[0], aliases=PAUSE_NAMES, help="Conveniently add a pause.")
		pause_mode.set_defaults(func=self.pause)

		# add / pause have two time arguments
		for double_time_mode in [add_mode, pause_mode]:
			double_time_mode.add_argument("time_from", metavar="TIME", help="Start time. " + time_arg_help_text)
			double_time_mode.add_argument("time_to", metavar="TIME", help="End time. " + time_arg_help_text)

		# DATE modes

		hours_mode = modes.add_parser(HOURS_NAMES[0], aliases=HOURS_NAMES, help="Print the hours worked")
		hours_mode.set_defaults(func=self.hours)
		hours_mode.add_argument("--until", "-u", metavar="TIME",
			help="Also show the hours that will have been worked at the given time.")
		hours_target = hours_mode.add_mutually_exclusive_group()
		target_arg_help_text_stub = "Also show the end time for "
		hours_target.add_argument("--target", "-t", dest="h_target", type=int,
			help=target_arg_help_text_stub + "a work day of the specified length")
		hours_target.add_argument("--eight", "-8", action="store_const", dest="h_target", const=8,
			help=target_arg_help_text_stub + "an 8 hour day (equivalent to --target 8).")

		# All time and date modes (start / stop / add / pause / hours) have the --on flag
		for any_time_mode in [start_mode, stop_mode, add_mode, pause_mode, hours_mode]:
			any_time_mode.add_argument("--on", "-o", metavar="DATE",
				help="The date to use in the form d(.| )m.?, such as \"1.1.\", \"12 2\", or \"28.1\".")

		# DATE/TIME independent modes

		cancel_mode = modes.add_parser(CANCEL_NAMES[0], aliases=CANCEL_NAMES, help="Cancel the current run")
		cancel_mode.set_defaults(func=self.cancel)

		status_mode = modes.add_parser(STATUS_NAMES[0], aliases=STATUS_NAMES, help="Print the current status")
		status_mode.set_defaults(func=self.status)
		status_mode.add_argument("--oneline", "-o", action="store_true", help="Print status in one line.")

		# MAINTENANCE modes

		rehash_mode = modes.add_parser(REHASH_NAME, help="Recompute the info file after manual edits.")
		rehash_mode.set_defaults(func=self.rehash)

		see_mode = modes.add_parser(SEE_NAME, help="See protocol info")
		see_mode.set_defaults(func=self.see)
		see_mode.add_argument("s_target", choices=["dir"], help="What to see")

		args = parser.parse_args()

		# For lack of a required flag
		if args.mode is None:
			parser.print_usage()
			sys.exit(2)

		if args.dry_run:
			print(">>> Dry run: Only output <<<")

		# Debug: Use temp dir
		if args.debug:
			self.dao = WorkDao("~/.work-debug")

		try:
			# Only verify the protocol for non-maintenance modes
			if args.mode not in MAINTENANCE_NAMES:
				self.dao.ensure_protocol_integrity()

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


	### Argument parsing / Step two ###


	def get_single_time(self, args) -> dt.datetime:
		""" Resolve the date and a single time argument. """

		if "time" not in args:
			raise RuntimeError("Invalid args – requires field \"time\"!")

		time_arg = args.time
		baseline_date:dt.date = self.get_date(args)
		rounding_mode:RoundingMode = self.get_rounding_mode(args)

		single_time:dt.datetime = self.resolve_time_argument(
			argument=time_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)

		return single_time


	def get_time_from_and_to(self, args) -> Tuple[dt.datetime, dt.datetime]:
		""" Resolve the date and from and to time arguments. """

		time_from_arg = args.time_from
		time_to_arg = args.time_to
		baseline_date:dt.date = self.get_date(args)
		rounding_mode:RoundingMode = self.get_rounding_mode(args)

		time_from:dt.datetime = self.resolve_time_argument(
			argument=time_from_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)
		time_to:dt.datetime = self.resolve_time_argument(
			argument=time_to_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)

		return (time_from, time_to)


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
			raise ValueError("String given to --at invalid; see --help")

		hour = int(match.group(1))
		minute = int(match.group(2))

		return dt.time(hour=hour, minute=minute)


	def get_date(self, args) -> dt.date:
		"""
		Evaluate the args to find the requested date.
		Modes:
		- Nothing given : Today
		- --on YY       : Parse specified date
		"""

		result_date:Optional[dt.date] = None

		# Date specified by --on
		if args.on:
			result_date = self.parse_date_str(args.on)
		# No date given – use today
		else:
			result_date = dt.date.today()

		return result_date


	def parse_date_str(self, argument: str) -> dt.date:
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

		if self.dao.has_entry(start_time):
			raise InvalidOperationWarning.cant("start protocol", "an existing protocol entry overlaps with the specified time")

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
			raise InvalidOperationWarning.cant("stop protocol", because="no run is currently active")

		if end_time < start_time:
			raise InvalidOperationWarning.cant(
				"stop protocol", because="requested end time is before the start time {}".format(
					self._readable_dt(start_time)))

		if end_time.date() != start_time.date():
			raise ValueError(
				"Dates of start and end time differ!\n"
				+ "Start date:          {}\n".format(start_time.strftime("%d.%m.%Y"))
				+ "Requested stop date: {}".format(end_time.strftime("%d.%m.%Y"))
			)

		if end_time == start_time:
			self.dao.cancel_run()
			print("End time is identical to start time – run cancelled.")
			return

		if self.dao.has_entry(end_time):
			raise InvalidOperationWarning.cant("stop protocol", "an existing protocol entry overlaps with the specified time")

		# Preconditions met: Run can be stopped.
		if not dry_run:
			self.dao.stop_run(end_time)

		print("Stopped work at {}".format(self._readable_dt(end_time)))


	# add #

	def add(self, args) -> None:
		""" Add a protocol entry consisting of start time, end time and optional date flag. """

		start_time:dt.datetime
		end_time:dt.datetime
		start_time, end_time = self.get_time_from_and_to(args)

		if self.dao.has_entry(start_time) or self.dao.has_entry(end_time):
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
		end_time, start_time = self.get_time_from_and_to(args)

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

		output:str

		start_time:Optional[dt.datetime] = self.dao.get_start_time()

		if start_time is None:
			output = "Inactive"
		else:
			output = "Active since {}".format(self._readable_dt(start_time))

		if args.oneline:
			print(output)
			return

		new_section = lambda s: "\n\n{}:\n\t".format(s)

		output += new_section("Hours")

		(minutes_protocol,
		minutes_active_run,
		active_run_is_relevant) = self._get_minutes_worked_on(requested_date=dt.date.today())
		total_minutes = minutes_protocol + minutes_active_run

		if total_minutes == 0:
			output += "Nothing"
		else:
			output += self._timedelta_str(minutes=total_minutes)

		output += " on record today"

		print(output)


	# hours #

	def hours(self, args) -> None:
		""" Print the hours worked. """

		requested_date:dt.date = self.get_date(args)
		(minutes_protocol,
		minutes_active_run,
		active_run_is_relevant) = self._get_minutes_worked_on(requested_date=requested_date)
		total_minutes = minutes_protocol + minutes_active_run

		message = "{} {} (".format(self._timedelta_str(total_minutes), self._readable_d(requested_date))

		if active_run_is_relevant:
			message += "{} on record + {} current run)".format(
				self._timedelta_str(minutes_protocol), self._timedelta_str(minutes_active_run))
		else:
			message += "no run active)"

		sub_mode_prefix = lambda x: "\n  [{}] ".format(x)

		if args.until:
			today:dt.date = dt.date.today()
			target:dt.datetime = self.resolve_time_argument(
				argument=args.until, baseline_date=today, rounding_mode=RoundingMode.UP)

			active_start:Optional[dt.datetime] = self.dao.get_start_time() if active_run_is_relevant else None
			prospective_start = active_start or self._dt_now_stripped()

			# Verify input correctness
			if target.date() < today or target < prospective_start:
				raise InvalidOperationWarning(
					"The target time supplied to --until needs to be after the (prospective) start time {}.".format(
						self._readable_dt(prospective_start)))

			message += sub_mode_prefix("Until") + self._get_hours_worked_until(worked_minutes=total_minutes, target=target)

		# Only continue if args.h_target is not None and not 0
		if args.h_target:
			message += sub_mode_prefix("Target") + self._get_target_status(worked_minutes=total_minutes, target_hours=args.h_target)

		print(message)


	def _get_minutes_worked_on(self, requested_date:dt.date) -> Tuple[float, float, bool]:
		""" Return the minutes worked on the requested date and whether the active run affects it. """

		the_days_records:List[Tuple[dt.datetime, dt.datetime]] = self.dao.get_entries(
			year=requested_date.year, month=requested_date.month, day=requested_date.day)

		minutes_protocol:float = 0.0
		for rec_start, rec_end in the_days_records:
			delta:float = self._minutes_difference(start=rec_start, end=rec_end)
			minutes_protocol += delta

		minutes_active_run:float = 0.0

		active_start = self.dao.get_start_time()
		active_run_relevant:bool = active_start is not None and active_start.date() == requested_date

		if active_run_relevant:
			minutes_active_run = self._minutes_difference(
				start=active_start,
				end=self._dt_now_stripped()
			)

		return minutes_protocol, minutes_active_run, active_run_relevant


	def _minutes_difference(self, start:dt.datetime, end:dt.datetime) -> float:
		return (end - start) / dt.timedelta(minutes=1)


	def _timedelta_str(self, minutes:float) -> str:
		""" Return a string representing the minutes (e.g. 150.0) as HH:MM (e.g. 2 h 30 m). """

		if minutes < 0:
			raise ValueError("Timedelta can only be computed for positive minute values.")
		elif minutes == 0:
			return "0 m"

		only_hours:int = int(minutes // 60)
		only_minutes:int = int(minutes % 60)
		hour_part:str = "" if only_hours == 0 else "{} h".format(only_hours)
		minute_part:str = "" if only_minutes == 0 else "{} m".format(only_minutes)

		return "{} {}".format(hour_part, minute_part).strip()


	def _get_hours_worked_until(self, worked_minutes:float, target:dt.datetime) -> str:
		""" Compute and stringify the worked hours at a given target time. """

		minutes_from_now:float = (target - self._dt_now_stripped()) / dt.timedelta(minutes=1)
		total_minutes:float = worked_minutes + minutes_from_now

		return "At target time {} you will have worked {}.".format(
			target.strftime(TIME_FORMAT_READABLE), self._timedelta_str(minutes=total_minutes))


	def _get_target_status(self, worked_minutes:float, target_hours:float) -> str:
		""" Compute and stringify the status towards a given time target. """

		target_minutes:float = target_hours * 60.0
		delta_minutes:float = target_minutes - worked_minutes

		if delta_minutes <= 0:
			return "Target of {} hours achieved!".format(target_hours)

		prospective_end:dt.datetime = self._dt_now_stripped() + dt.timedelta(minutes = delta_minutes)

		message = "Work "
		if not self.dao.run_active():
			message += "from now "

		message += "until {} for an {} hour day.".format(prospective_end.strftime("%H:%M"), target_hours)
		return message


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


	### Convenience functions ###


	def _datetime_from_struct_time(self, struct_time: time.struct_time) -> dt.datetime:
		return dt.datetime.fromtimestamp(time.mktime(struct_time))


	def _dt_now_stripped(self) -> dt.datetime:
		""" Return the current time, with seconds and microseconds set to 0. """
		return dt.datetime.now().replace(second=0, microsecond=0)


### Warnings and Exceptions ###


class InvalidOperationWarning(Warning):
	pass

	@staticmethod
	def cant(do:str, because:str):
		return InvalidOperationWarning("Can't {} – {}!".format(do, because))


### Main program trigger ###

if __name__ == "__main__":
	Work().main()
