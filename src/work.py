#!/usr/bin/env python3

""" The work time log app tracks working hours in an interaction model similar to git. """

import datetime as dt
import re
import sys
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple

from work_components import util
from work_components.arguments import (
	Arguments,
	ADD_NAME,
	MAINTENANCE_NAMES,
	SWITCH_NAME,
	START_NAME,
	STOP_NAME,
)
from work_components.consts import DIRECTORY, DIRECTORY_DEBUG
from work_components.container import ProtocolMeta, Record
from work_components.rc_dao import RC
from work_components.vacation_dao import VacationFile
from work_components.work_dao import WorkDao

assert sys.version_info >= (3, 8)


VERSION:str = "0.92"

# Formats
TIME_FORMAT = "%H:%M"
DATE_FORMAT = "%d.%m.%Y"
DATE_FORMAT_FULL = "%A, " + DATE_FORMAT


class RoundingMode(Enum):
	NONE = 0
	DOWN = 1
	UP = 2


class Work(object):

	def __init__(self):
		self.dao:WorkDao = None
		self.configuration:RC = None


	def _reinit(self, base_dir:str) -> None:
		""" Connect the DAO and load the RC """

		# Connect the DAO
		self.dao = WorkDao(base_dir)

		# Load configuration
		self.configuration = RC.load_rc()
		self.verify_configuration()


	def main(self) -> None:
		""" Main program flow. """

		# Argument parsing
		parser = Arguments.create_argparser(version=VERSION, program=self)
		args = parser.parse_args()

		if args.help_verbose:
			Arguments.print_verbose_help(parser)
			sys.exit(0)

		# For lack of a required=True argument
		if args.mode is None:
			parser.print_help()
			sys.exit(2)

		if args.dry_run:
			print(">>> Dry run: Only output <<<")

		try:
			# Connect DAO with normal or debug dir and load RC file
			self.base_dir = DIRECTORY if not args.debug else DIRECTORY_DEBUG
			self._reinit(base_dir=self.base_dir)

			# <MIGRATE-v2-to-v3> functionality. To be removed!
			if self.dao.ifile_protocol_version == 2:
				print("Protocol version 2 detected – migrating...")
				self.dao.migrate()
				self.dao.update_info_file()

				print("""
               ___        __  __                   _____
      _   __  |__ \       \ \ \ \         _   __  |__  /
     | | / /  __/ /        \ \ \ \       | | / /   /_ <
     | |/ /  / __/         / / / /       | |/ /  ___/ /
     |___/  /____/        /_/ /_/        |___/  /____/

             <welcome to the next generation>

				""")

				print("Protocol upgraded to version 3! Please try again.")
				sys.exit(1)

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
			print(f"{Color.color('ERROR', Color.RED)}: {err}")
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
		print(f"Invalid state detected! A run started at {self._readable_dt(active_start)} is still active.\n")

		# Read input, strip and lower
		user_says:str = input(
			"To add to protocol, enter an end time (%H:%M). Cancel the run with \"cancel\", abort with \"abort\":\n"
		).strip().lower()

		if user_says == "abort" or not user_says:
			print("Aborted")
			sys.exit(1)
		elif user_says == "cancel":
			self.dao.cancel_run()
		else:
			# If the string is not parseable, this will raise an exception
			parsed_time:dt.time = self.parse_time_str(user_says)
			end_time:dt.datetime = dt.datetime.combine(active_start, parsed_time)
			category: str = input("Category? (leave empty for none): ")
			message: str = input("Message?  (leave empty for none): ")
			self._stop(end_time=end_time, category=category, message=message)

		print("\nState fixed. Please retry.")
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

		if args.mode not in [START_NAME, STOP_NAME]:
			raise ValueError("Expecting start or stop mode!")

		time_arg = args.time
		# start and stop do not allow a date other than today
		baseline_date:dt.date = dt.date.today()
		rounding_mode:RoundingMode = RoundingMode.DOWN
		if args.mode == STOP_NAME:
			rounding_mode = RoundingMode.UP

		single_time:dt.datetime = self.resolve_time_argument(
			argument=time_arg, baseline_date=baseline_date, rounding_mode=rounding_mode)

		return single_time


	def get_time_from_and_to(self, args, baseline_date:dt.date) -> Tuple[dt.datetime, dt.datetime]:
		""" Resolve the from and to time arguments. """

		if args.mode not in [ADD_NAME, SWITCH_NAME]:
			raise ValueError("Expecting add or switch mode!")

		# Add and pause work in reverse: when adding / pausing with "now now" at 12:50, we
		# expect it to resolve to "12:45 13:00", not to "12:50 12:50" or "13:00 12:45".
		from_rounding_mode = RoundingMode.DOWN
		to_rounding_mode = RoundingMode.UP

		time_from:dt.datetime = self.resolve_time_argument(
			argument=args.time_from,
			baseline_date=baseline_date,
			rounding_mode=from_rounding_mode
		)
		time_to:dt.datetime = self.resolve_time_argument(
			argument=args.time_to,
			baseline_date=baseline_date,
			rounding_mode=to_rounding_mode
		)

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
			raise ValueError(f"buckets expected to be in range [1, 60]; got: {buckets}")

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

		if "today".startswith(argument):
			return dt.date.today()
		elif "yesterday".startswith(argument):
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
		date_pattern = r"(\d{1,2})\.((\d{1,2})\.(\d{2}|\d{4})?)?"

		match = re.fullmatch(date_pattern, argument)
		if not match:
			raise ValueError(f'The date string "{argument}" can\'t be parsed; see --help.')

		day = int(match.group(1))

		# The month and year might not be given; in that case we use the current one
		today = dt.date.today()

		given_month:Optional[str] = match.group(3)
		month = int(given_month) if given_month is not None else today.month
		given_year:Optional[str] = match.group(4)
		year: int = today.year
		if given_year is not None:
			if len(given_year) == 2:
				given_year = f"20{given_year}"
			year = int(given_year)

		return dt.date(year=year, month=month, day=day)


	def resolve_day_argument(self, argument:str) -> dt.date:
		today:dt.date = dt.date.today()
		last_seven_days:List[dt.date] = self._get_period(period_start=today-dt.timedelta(days=6), period_end=today)
		indices:List[int] = [d.weekday() for d in last_seven_days]
		day_names:List[str] = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
		# Build a list of the last seven weekday names in the order they appeared (ending today).
		day_names = [day_names[i] for i in indices]

		match:Tuple[int, float] = (0, 0.0)
		argument = argument.lower()
		for day_name in day_names:
			# Full match
			if argument == day_name:
				match = (day_names.index(day_name), 1.0)
				break
			# Partial match, e. g. "mon" for "monday" -> 50 %
			elif day_name.startswith(argument):
				new_match = len(day_name) / len(argument)
				if new_match > match[1]:
					match = (day_names.index(day_name), new_match)
		if match[1] == 0.0:
			raise ValueError("Given argument does not match anything")

		# Match with weekday with same index
		day_index = match[0]
		return last_seven_days[day_index]


	### Modes ###


	# start #

	def start(self, args) -> None:
		"""	Start the protocol based on the given arguments. """

		start_time:dt.datetime = self.get_single_time(args)
		self._start(start_time=start_time, dry_run=args.dry_run)


	def ensure_valid_start_time(self, start_time:dt.datetime, action:str ="start protocol", time_desc:str = "starting time") -> None:
		""" Check if a run could be started with the given start time.
		Raises `InvalidOperationWarning` if not. """

		if self.dao.has_entry(start_time=start_time):
			raise InvalidOperationWarning.cant(action, f"an existing protocol entry overlaps with the specified {time_desc}")

		if start_time.date() != dt.date.today():
			raise InvalidOperationWarning.cant(action, f"{time_desc} needs to be today")

		# Allows starting only a few minutes early
		m:float = 10
		if start_time > (dt.datetime.now() + dt.timedelta(minutes=m)):
			raise InvalidOperationWarning.cant(action, f"{time_desc} may not be more than {m} minutes in the future")


	def _start(self, start_time:dt.datetime, dry_run:bool = False) -> None:
		"""	Start the protocol with the given start time. """

		if self.dao.run_active():
			raise InvalidOperationWarning.cant("start protocol", "a run is still active")

		self.ensure_valid_start_time(start_time=start_time)

		if not dry_run:
			self.dao.start_run(start_time)

		print(f"Started work at {self._readable_dt(start_time)}")


	# stop #

	def stop(self, args) -> None:
		""" Stop the protocol based on the given arguments. """
		end_time:dt.datetime = self.get_single_time(args)
		self._stop(
			end_time=end_time,
			category=args.category,
			message=args.message,
			check_autopause=True,
			dry_run=args.dry_run
		)


	def _stop(
		self,
		end_time: dt.datetime,
		category: str,
		message: str,
		check_autopause: bool = False,
		dry_run: bool = False
	) -> None:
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
			self.dao.stop_run(end_time=end_time, category=category, message=message)

		print(f"Stopped work at {self._readable_dt(end_time)}")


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

		raise NotImplementedError("Not implemented: autopause is currently broken and will probably be removed.")

		self._pause(pause_start=pause_start, pause_end=pause_end, dry_run=dry_run)

		readable_pause_times:Tuple[str, str] = self.configuration.get_autopause_times_strf(TIME_FORMAT)
		print("Added autopause from %s to %s. (Disable this function in the RC file.)" % readable_pause_times)


	def _autopause_affects_slot(self, slot:Record, autopause:Record) -> bool:
		""" Checks whether the given autopause would be triggered by the given slot.
		Assumes that slot and autopause are on the same day and do not span multiple dates. """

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
			self.dao.add_protocol_entry(
				start_time=start_time,
				end_time=end_time,
				category=args.category,
				message=args.message
			)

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
				f"requested end time is before the start time {self._readable_dt(start_time)}")

		if self.dao.has_entry(start_time=start_time, end_time=end_time):
			raise InvalidOperationWarning.cant(operation,
				"an existing protocol entry overlaps with the specified time")


	# switch #

	def switch(self, args) -> None:
		"""
		Switch based on the given arguments. Convenience function for stop + start.
		
		Two functions:
		- switch A B -> stop at time A, start at B (e.g. after taking a break)
		- switch A -> stop at A and immediately start again (e.g. after switching tasks)
		"""

		if not 1 <= len(args.time_s) <= 2:
			raise ValueError(f"Either one or two time arguments are allowed, but got {len(args.time_s)}.")

		stop_time: dt.datetime
		start_time: dt.datetime
		if len(args.time_s) == 1:
			stop_time = start_time = self.resolve_time_argument(
				args.time_s[0], dt.date.today(), rounding_mode=RoundingMode.DOWN
		)
		else:
			args.time_from, args.time_to = args.time_s
			stop_time, start_time = self.get_time_from_and_to(args, dt.date.today())

		self._switch(
			stop_time=stop_time,
			start_time=start_time,
			category=args.category,
			message=args.message,
			dry_run=args.dry_run
		)


	def _switch(
		self,
		stop_time: dt.datetime,
		start_time: dt.datetime,
		category: str,
		message: str,
		dry_run: bool
	):
		"""
		Switch tasks at the given time points.

		`category` and `message` will be added to the stopped run.
		"""

		if not self.dao.run_active():
			raise InvalidOperationWarning.cant("switch", "no run is currently active")

		if stop_time > start_time:
			raise InvalidOperationWarning.cant("switch", "specified stop time needs to lie before the restart time")

		self.ensure_valid_start_time(start_time=start_time, action="switch", time_desc="restart time")

		if dry_run:
			print("Would stop the current run at {} and restart work at {}".format(
				self._readable_dt(stop_time),
				self._readable_dt(start_time)
			))
			return

		# Stop at the beginning of the pause, restart at the end of the pause
		self._stop(
			end_time=stop_time,
			category=category,
			message=message,
			dry_run=dry_run,
		)
		self._start(start_time=start_time, dry_run=dry_run)


	# cancel #

	def cancel(self, args) -> None:
		""" Cancels the current run. """

		if not self.dao.run_active():
			print("No active run")
		else:
			if not args.dry_run:
				self.dao.cancel_run()
			print("Run cancelled")


	# resume #

	def resume(self, args) -> None:
		""" Resumes the last run. """
		
		if self.dao.run_active():
			raise InvalidOperationWarning.cant("resume run", "a run is currently active")

		protocol:ProtocolMeta = self.dao.get_container(dt.date.today())
		records_today:List[Record] = protocol.get_entries()

		if not records_today:
			raise InvalidOperationWarning.cant("resume run", "no records stored for today")

		last_today:Record = records_today[-1]
		if not args.dry_run:
			protocol.remove(record=last_today)
			self.dao.update_info_file()

		print(f"Protocol entry {last_today.strftime(TIME_FORMAT)} removed. Resuming...")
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
		elif active_start > dt.datetime.now():
			output = (
				Color.color("Scheduled", Color.BLUE)
				+ f" to start work at {self._readable_dt(active_start)}"
			)
		else:
			output = Color.color("Active", Color.BLUE) + " since {} ({})".format(
				self._readable_dt(active_start),
				self._timedelta_str(minutes_active_run)
			)

		if args.oneline:
			print(output)
			return

		total_minutes_worked = minutes_protocol + minutes_active_run
		entries_today:List[Record] = self.dao.get_entries_date(today)
		output += "\n> " + self._timedelta_str(total_minutes_worked) + " worked until now – "
		if minutes_protocol > 0:
			num:int = len(entries_today)
			output += "{} {} on record".format(num, "entry" if num == 1 else "entries")
		else:
			output += "nothing on record"
		if entries_today:
			# We assume the entries are sorted by time in ascending order.
			output += f"\n> Last entry ends at {entries_today[-1].end.strftime('%H:%M')}"

		new_section = lambda s: f"\n\n{s}:"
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
		start_time: Optional[dt.datetime] = self.dao.get_start_time()
		minutes_logged, minutes_active_run = self._total_minutes_worked_today()
		total_minutes_worked:float = minutes_logged + minutes_active_run
		new_section = lambda: "\n> "

		# Get the configured autopause for later.
		autopause:Optional[Record] = None
		if self.configuration.autopause is not None:
			pause_start:dt.datetime
			pause_end:dt.datetime
			pause_start, pause_end = self.configuration.get_autopause_times_today()
			autopause = Record(start=pause_start, end=pause_end)

			# Ignore pause if requested by user (we just pretend that no autopause is set)
			if args.h_no_pause:
				autopause = None

		# Track if the autopause has been considered (pro tip: lists are mutable)
		autopause_considered:List[bool] = [False]

		# Check if active run overlaps an autopause
		message_end: str = ""
		if start_time and autopause and self._autopause_affects_slot(
			slot=Record(start=start_time, end=self._dt_now_stripped()),
			autopause=autopause
		):
			minutes_active_run -= autopause.get_minutes()
			autopause_considered[0] = True
			message_end = "*"

		output:str = "{} on record, {} active run{}".format(
			self._timedelta_str(minutes_logged),
			self._timedelta_str(minutes_active_run),
			message_end
		)

		# If start_time is None, no run is active. Then we assume we would start a run now.
		prospective_start:dt.datetime = (
			start_time or
			self.resolve_time_argument(
				argument="now",
				baseline_date=dt.date.today(),
				rounding_mode=RoundingMode.DOWN,
			)
		)

		## Optional modes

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
				minutes_logged=minutes_logged,
				minutes_active_run=minutes_active_run,
				target_hours=args.h_target,
				prospective_start=prospective_start,
				autopause=autopause,
				autopause_considered=autopause_considered # out
			)

		# Calculate the remaining hours for a full workday (respecting the week balance)
		if args.h_workday:
			output += new_section()
			output += self._get_workday_end_time_msg(
				minutes_logged=minutes_logged,
				minutes_active_run=minutes_active_run,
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
			output += f"\n * (assuming a pause from {pause_start_str} to {pause_end_str})"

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
		self, minutes_logged:float, minutes_active_run:float, target_hours:float,
		prospective_start:dt.datetime, autopause:Optional[Record],
		autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the status towards a given time target. """

		target_minutes = target_hours * 60.0

		# Remove ".0" for full hours
		if int(target_hours) == target_hours:
			target_hours = int(target_hours)

		return self._get_end_time_msg(
			minutes_logged=minutes_logged,
			minutes_active_run=minutes_active_run,
			target_minutes=target_minutes,
			prospective_start=prospective_start,
			autopause=autopause,
			autopause_considered=autopause_considered, # out
			target_explainer=f"for a {target_hours} hour day",
			completed_msg=f"Target of {target_hours} hours {Color.color('achieved', Color.GREEN)}!"
		)


	def _get_workday_end_time_msg(
		self, minutes_logged:float, minutes_active_run:float,
		prospective_start:dt.datetime, autopause:Optional[Record],
		autopause_considered:List[bool] # out
	) -> str:
		""" Compute and stringify the end time for a full workday, respecting the current week balance. """

		minutes_today:float = self._minutes_per_day(day=dt.date.today())
		minute_balance_up_to_today:float = self._minute_balance_up_to(day=dt.date.today())
		target_minutes:float = minutes_today + minute_balance_up_to_today

		completed_msg:str = f"Workday {Color.color('finished', Color.GREEN)}!"

		target_explainer:str
		timedelta_str:str = self._timedelta_str(abs(minute_balance_up_to_today))
		if minute_balance_up_to_today < 0:
			target_explainer = "to clear your overtime of " + timedelta_str
		elif minute_balance_up_to_today > 0:
			target_explainer = "to recover from your undertime of " + timedelta_str
		else:
			target_explainer = "for a full workday"

		return self._get_end_time_msg(
			minutes_logged=minutes_logged,
			minutes_active_run=minutes_active_run,
			target_minutes=target_minutes,
			prospective_start=prospective_start,
			autopause=autopause,
			autopause_considered=autopause_considered, # out
			target_explainer=target_explainer,
			completed_msg=completed_msg
		)


	def _get_end_time_msg(
		self, minutes_logged:float, minutes_active_run:float, target_minutes:float,
		prospective_start:dt.datetime, autopause:Optional[Record],
		autopause_considered:List[bool], # out
		target_explainer:str, completed_msg:str
	) -> str:
		"""
		Compute the end time for a day of the specified hours.
		Returns: None if target is achieved.

		Side effect: Sets the bool value in `autopause_considered` to True if it was.
		"""

		# If the expected hours were already reached before this run, we can immediately return.
		if minutes_logged >= target_minutes:
			return completed_msg

		message_end:str = ""
		worked_minutes:float = minutes_logged + minutes_active_run
		delta_minutes:float = target_minutes - worked_minutes

		prospective_end:dt.datetime
		# If a run is active, worked_minutes includes the minutes up to now, so we have
		# to calculate the end from _dt_now_stripped().
		if self.dao.run_active():
			prospective_end = self._dt_now_stripped()
		# If not, we have to base the end time on the prospective start time.
		else:
			prospective_end = prospective_start
		prospective_end += dt.timedelta(minutes=delta_minutes)

		# If an autopause is configured and affects the slot, we assume it will be taken
		# and add the required extra minutes to recalculate the prospective_end.
		if autopause and self._autopause_affects_slot(
			slot=Record(start=prospective_start, end=prospective_end),
			autopause=autopause
		):
			autopause_considered[0] = True
			prospective_end += dt.timedelta(minutes=autopause.get_minutes())
			message_end = "*"

		# The end time might lie on the next day. We don't support multi-day runs, so we catch this here.
		if prospective_end.date() != dt.date.today():
			return "Given target hours can't be completed anymore today!" + message_end

		# End time has already been reached
		if prospective_end <= self._dt_now_stripped():
			return completed_msg + message_end

		# End time not yet reached

		message:str
		if not self.dao.run_active():
			message = f"Start now ({prospective_start.strftime('%H:%M')}) and work "
		else:
			message = "Work "
		message += f"until {prospective_end.strftime(TIME_FORMAT)} "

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

		message += f" ({self._timedelta_str(minutes_to_work)} total)"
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
				raise InvalidOperationWarning.cant("list day", "given input \"" + args.day + "\" does not match any day")
			selected_days = [day_day]
		# Default: args.date
		else:
			try:
				date_day:dt.date = self.get_date(args)
			except ValueError:
				raise InvalidOperationWarning.cant("list date", "given input \"" + args.date + "\" could not be parsed")
			selected_days = [date_day]

		self._list(
			days=selected_days,
			list_empty=args.list_empty,
			include_active=args.include_active,
			print_breaks=args.with_breaks,
			only_time=args.only_time,
		)


	def _list(
		self,
		days: List[dt.date],
		list_empty: bool,
		include_active: bool,
		print_breaks: bool,
		only_time: bool
	) -> None:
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

			active_run_to_include: Optional[Record] = None
			if active_run is not None and active_run.start.date() == day:
				active_run_to_include = active_run

			if len(records) == 0 and not list_empty and active_run_to_include is None:
				continue

			output_lines = self._evaluate_day(
				day=day,
				records=records,
				print_breaks=print_breaks,
				only_time=only_time,
				active_run_to_include=active_run_to_include,
			)
			total_number_of_records += len(records)
			output.extend(output_lines)
			output.append("")
			total_minutes_worked += self._minutes_logged_on(day)

		# Add info if no result (when omitting empty records)
		if not output:
			none_found_msg:str = "No records found"
			# Single day
			if len(days) == 1:
				none_found_msg += " on " + days[0].strftime(DATE_FORMAT_FULL)
			# Continuous period (each two consecutive list elements are directly adjacent days)
			elif all([days[i-1] == days[i] - dt.timedelta(days=1) for i in range(1,len(days))]):
				none_found_msg += " for the period from {} to {}".format(
					days[0].strftime(DATE_FORMAT), days[-1].strftime(DATE_FORMAT))
			else:
				none_found_msg += " for the selected days:\n{}".format(
					", ".join([d.strftime(DATE_FORMAT) for d in days]))

			output.append(none_found_msg)
		# Add summary if more than one element
		elif len(days) > 1:
			output.append(Color.bold("Total: {} records, {} worked".format(
				total_number_of_records, self._timedelta_str(total_minutes_worked))))
		else:
			output = output[:-1]

		for line in output:
			print(line)


	def _evaluate_day(
		self,
		day: dt.date,
		records: List[Record],
		print_breaks: bool,
		only_time: bool,
		active_run_to_include: Optional[Record] = None,
	) -> List[str]:
		"""
		Produce a list of output strings describing the records stored on the given day.
		Return the output list as well as the number of records.

		:param print_breaks: If true, intertwine the break times with the listed entries.
		:param only_time: If true, omit optional record fields from output.
		:param active_run_to_include: If given, the "active run" will be added to the output.
		"""

		# Add the year to the printout if it's not the current year
		date_fmt:str = "%d.%m." if day.year == dt.date.today().year else "%d.%m.%Y"

		result:List[str] = []
		result.append("{: <3}, {}: {} records{}".format(
			day.strftime("%a"),
			day.strftime(date_fmt),
			len(records),
			" (+ active run)" if active_run_to_include is not None else "",
		))

		if active_run_to_include is not None:
			records.append(active_run_to_include)

		total_minutes:float = 0.0
		total_break_minutes:float = 0.0
		prin_table: util.PrinTable = util.PrinTable()

		for i, record in enumerate(records):
			minutes:float = record.get_minutes()
			total_minutes += minutes
			row: List[str] = [f"{record.strftime(TIME_FORMAT)}", f" | {self._timedelta_str(minutes)}"]

			# Add break info after all but the last entry
			if print_breaks:
				break_str, break_length = self._break_str(records, i)
				total_break_minutes += break_length
				row.append(Color.color(break_str, Color.GRAY))

			# Add optional attributes
			if not only_time:
				category: str = f"  ({record.category})" if record.category else " "
				message: str = f' "{record.message}"' if record.message else " "
				row.extend([category, message])

			prin_table.add_row(row)

		if active_run_to_include is not None:
			# Note: If we were to just add a row to the table, the first column would
			# be too wide (the color codes are not handled correctly by PrinTable).
			prin_table.rows[-1][0] = "{} – {}  ".format(
				active_run_to_include.start.strftime(TIME_FORMAT),
				Color.color("now", Color.BLUE),
			)

		for row in prin_table.printable():
			result.append("".join(row).strip())

		if len(records) > 0:
			result[0] = Color.bold(result[0])
			result.append(" " * 13 + f" = {self._timedelta_str(minutes=total_minutes)}")
			if print_breaks:
				result[-1] = (
					result[-1]
					+ Color.color(f" (+ {self._timedelta_str(total_break_minutes)} of breaks)", Color.GRAY)
				)

		return result


	def _break_str(self, records: List[Record], i: int) -> Tuple[str, float]:
		""" Create a break string for the given row. Skips last row. """
		if i == len(records) - 1:
			return "", 0

		break_to_next = Record(start=records[i].end, end=records[i+1].start)
		break_length:float = break_to_next.get_minutes()
		return f"  ~ {self._timedelta_str(break_length)} break", break_length


	# day #

	def day(self, args) -> None:
		""" List the current day, including the active run. """
		self._list(
			[dt.date.today()],
			list_empty=True,
			include_active=True,
			print_breaks=True,
			only_time=False,
		)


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
			print(f"Selected record: {record.strf(TIME_FORMAT)}\n")

			new_start: dt.datetime = self._new_time_or_not(time_name="start", old_val=record.start)
			new_end: dt.datetime = self._new_time_or_not(time_name="end", old_val=record.end)
			new_category: str = input(f"New category? ({record.category}) ").strip() or record.category
			new_message: str = input(f"New message? ({record.message}) ").strip() or record.message
			new_record: Record = Record(
				start=new_start,
				end=new_end,
				category=new_category,
				message=new_message
			)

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

		user_choice = input(f"New {time_name} time? ({old_val.strftime(TIME_FORMAT)}) ")
		if user_choice == "":
			return old_val

		try:
			return self.resolve_time_argument(argument=user_choice,
				baseline_date=old_val.date(), rounding_mode=RoundingMode.NONE)
		except ValueError as e:
			print(f"{Color.color('Parse error', Color.RED)}: {str(e)}")
			return self._new_time_or_not(time_name, old_val)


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
			print(f"[{i}] {record.strf(TIME_FORMAT)}")
		print()

		user_choice:str = ""
		while user_choice not in ["all"] + [str(i) for i in all_indices]:
			user_choice = input(f"Which element? Enter an index [{0}..{len(records) - 1}] or \"all\": ")

		selected_indices:List[int] = []
		if user_choice == "all":
			selected_indices = all_indices
		else:
			selected_indices = [int(user_choice)]

		return protocol, [zipped_records[i] for i in selected_indices]


	def _end_manipulation_mode(self, num_edited:int, verb:str) -> None:
		""" Print result message, update info hash. """

		print(verb.capitalize() + f" {num_edited} record{'s' if num_edited != 1 else ''}")

		# Only update the info hash if we actually changed something (double-check)
		if num_edited > 0:
			self.dao.update_info_file()


	def manage_vacation(self, args) -> None:
		""" Manage vacation days (add, remove, list). """

		if args.add or args.remove:
			self._add_or_remove_vacation_day(
				add=args.add,
				remove=args.remove,
			)
			return

		# Default: List (even if no mode was selected)
		vacation_year = args.list or dt.date.today().year
		self._list_vacation_days(vacation_year=vacation_year)


	def _add_or_remove_vacation_day(self, add, remove) -> None:
		""" If add is set, add the day. If remove is, remove. """

		date_arg = add or remove
		vacation_date: dt.date = self.resolve_date_argument(date_arg)
		vacation_file = VacationFile(work_directory=self.base_dir, year=vacation_date.year)

		if add:
			vacation_file.add(date=vacation_date)
		elif remove:
			vacation_file.remove(date=vacation_date)


	def _list_vacation_days(self, vacation_year: int) -> None:
		""" List vacation days of the given `VacationFile`. """

		days: List[str] = list(VacationFile(self.base_dir, vacation_year).get_days())
		if not days:
			print(f"No vacation days stored for {vacation_year}.")
			return

		print(f"Vacation days for {vacation_year}:")
		for day in days:
			print(f"  {day}")


	# rehash #

	def rehash(self, args) -> None:
		""" Recompute the info file hash (after reconfirming). """

		userSays:str = input("Do you really want to update the verification hash?"
			+ " This will validate all possibly erroneous manual edits! [y/N]\n")
		if userSays.lower() in "yj":
			self.dao.update_info_file()
			print("Hash updated")
		else:
			print("Cancelled")


	# config #

	def config(self, args) -> None:
		"""
		Check and interact with the configuration (RC and hardcoded).
		Formerly `rc()` and `see()`.
		"""

		if args.create:
			try:
				RC.create_rc_file()
				return
			except FileExistsError:
				raise InvalidOperationWarning.cant("create RC file", "file already exists")
		elif args.expected:
			print(RC.example_rc_file())
			return
		elif args.see:
			self._see(s_target=args.see)
			return

		# Default: Print configuration path
		print(f"Runtime configuration file path: {RC.path()}")


	def _see(self, s_target) -> None:
		""" See configuration details. """

		if s_target == "dir":
			print(f"Protocol directory: {self.dao.protocol_directory}")
		elif s_target == "holidays":
			for d, h in self.configuration.reduced_hour_days.items():
				h_string = "(" + str(h) + " hours)" if h else ""
				print(f"{d.strftime(DATE_FORMAT)} {h_string}")
		elif s_target == "autopause":
			if self.configuration.autopause is None:
				print("No autopause")
			else:
				print("%s – %s" % self.configuration.get_autopause_times_strf(TIME_FORMAT))
		# When adding a new option, make sure to update the "choices" of the ArgumentParser!
		else:
			raise NotImplementedError(f"Target {s_target} unknown")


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

		minutes_active_run:float = util.minutes_difference(start=active_start, end=self._dt_now_stripped())
		# Fixes bug for future start in which case a negative number is returned.
		return max(minutes_active_run, 0)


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

		hour_part:str = "" if only_hours == 0 else f"{only_hours} h"
		minute_part:str = "" if only_minutes == 0 else f"{only_minutes} m"

		return f"{hour_part} {minute_part}".strip()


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

		# This method is the single place where expected hours are calculated.
		# That means that we only need to consider vacations or holidays here.

		result:List[Tuple[dt.date, float]] = []
		normal_hours:List[float] = [8.0] * 5 + [0.0] * 2

		years: Set[int] = {d.year for d in days}
		vacation_files: Dict[int, VacationFile] = {
			year: VacationFile(self.base_dir, year)
			for year in years
		}

		for day in days:
			# We don't need the list index of the day, but its relative "index" in its week.
			hours = normal_hours[day.weekday()]
			if day in self.configuration.reduced_hour_days:
				hours = self.configuration.reduced_hour_days[day]
			# Even if hours were reduced by the holiday, a vacation day always sets them to zero.
			if vacation_files[day.year].contains(day):
				hours = 0.0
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
		sunday:dt.date = monday + dt.timedelta(days=6)
		week:List[dt.date] = self._get_period(period_start=monday, period_end=sunday)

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
	GRAY = 242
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
		return InvalidOperationWarning(f"Can't {do} – {because}!")


### Main program trigger ###

def main():
	Work().main()

if __name__ == "__main__":
	try:
		main()
	except KeyboardInterrupt:
		print("Cancelled")
		sys.exit(130)
