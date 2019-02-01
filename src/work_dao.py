#!/usr/bin/env python3
# encoding=utf-8

""" The DAO for the work module. """

import csv
import datetime as dt
from enum import Enum
import hashlib
import os
import re
import time
from typing import List, Iterator, Tuple, Dict, Optional


PROTOCOL_VERSION = 2

# Paths
PROTOCOL_DIRECTORY = os.path.expanduser("~/.work")
PROTOCOL_FILE_EXTENSION = "wprot"
INFO_FILE_PATH = os.path.join(PROTOCOL_DIRECTORY, "info.winf")
RUN_FILE_PATH = os.path.join(PROTOCOL_DIRECTORY, "running.wtime")

# Formats
TIME_FORMAT = "%Y-%m-%d %H:%M"

# Patterns
INFO_FILE_PATTERN = r"work-time-protocol/protocol-v(\d{1,2})/last-edit:(\d{4}-\d{2}-\d{2}\s\d{2}:\d{2})/hash:([^\n]+)\n"
TIME_PATTERN = r"\d{4}-\d{2}-\d{2}\s\d{2}:\d{2}"
YEAR_DIR_PATTERN = r"\d{4}"
MONTH_DIR_PATTERN = r"([1-9]|1[0-2])"
DAY_PATTERN = r"([1-2]?[1-9]|3[0-1])"
DAY_FILE_PATTERN = DAY_PATTERN + r"\." + PROTOCOL_FILE_EXTENSION


### Interface ###


def start_run(start_time: dt.datetime) -> None:
	""" Start a run at the given time. Raises on invalid operation. """

	if os.path.lexists(RUN_FILE_PATH):
		raise IOError("File \"{}\" exists already! Could not create.".format(RUN_FILE_PATH))

	with open(RUN_FILE_PATH, "w") as time_file:
		time_file.write(start_time.strftime(TIME_FORMAT))


def stop_run(end_time: dt.datetime) -> None:
	""" Stop a run at the given time. Raises on invalid operation. """

	start_time = get_start_time()
	if start_time is None:
		raise RuntimeError("Tried to stop, but no run is active!")

	_add_new_protocol_entry(start_time, end_time)
	os.remove(RUN_FILE_PATH)


def cancel_run() -> None:
	""" Cancel any currently active run. """
	os.remove(RUN_FILE_PATH)


def run_active() -> bool:
	""" Convenience function to check if a run is active. """
	return get_start_time() != None


def get_start_time() -> Optional[dt.datetime]:
	"""
	Try to retrieve the start time from the run file.

	Returns: None if no run is active.
	"""

	if not os.path.lexists(RUN_FILE_PATH):
		return None

	content = None
	with open(RUN_FILE_PATH, "r") as run_file:
		content = run_file.read()

	try:
		return dt.datetime.strptime(content, TIME_FORMAT)
	except ValueError:
		raise IOError("Invalid run file! Please delete or fix. (Path: {})".format(RUN_FILE_PATH))


def get_entries(
		year:Optional[int] = None,
		month:Optional[int] = None,
		day:Optional[int] = None
	) -> List[Tuple[dt.datetime, dt.datetime]]:
	""" Load all currently stored entries (excluding a possible active run). """

	_verify_date_arguments(year=year, month=month, day=day)

	if protocol_empty():
		return []

	entries_container:ProtocolMeta = ProtocolMeta()

	# Load all
	if year is None:
		entries_container = _load_protocol()
	# Only year given -> Load all months in the given year
	elif month is None:
		entries_container = _load_protocol_year(year=year)
	# Only year and month given -> Load all days in the given month
	elif day is None:
		entries_container = _load_protocol_month(year=year, month=month)
	# y, m, d given -> Load given day
	else:
		entries_container = _load_protocol_day(year=year, month=month, day=day)

	return entries_container.get_entries()


def protocol_empty() -> bool:
	""" Fast check if the protocol is empty. """
	return not _list_protocol_years()


def ensure_protocol_integrity() -> None:
	"""
	Check all preconditions for valid file operations.
	- Ensure a valid directory exists, otherwise create it.
	- Check if a protocol exists and the corresponding info file matches it.
	Raises if invalid directory structure or files are found.
	"""

	_ensure_protocol_dir_exists()

	years:List[int] = _list_protocol_years()
	protocol_folders_exist = bool(years)
	protocol:Protocol = _load_protocol()
	protocols_exist = bool(protocol.get_entries())

	if protocol_folders_exist and not protocols_exist:
		raise IOError("Protocol folders exist, but they don't contain any protocols. Please clean up the workspace.")

	protocol_info_exists = os.path.lexists(INFO_FILE_PATH)

	# If no protocols and no info file exist, they can be created safely.
	if not protocols_exist and not protocol_info_exists:
		return

	# If just one exists, something has gone wrong.
	if protocols_exist ^ protocol_info_exists:
		raise IOError("A required file is missing! (Either the protocol or the protocol info file does not exist.)")

	info_file_content = None
	info_file_split:List[str] = []
	info_file_match = None
	with open(INFO_FILE_PATH) as info_file:
		info_file_content = info_file.read()
		info_file_split = info_file_content.split("/")
		info_file_match = re.fullmatch(INFO_FILE_PATTERN, info_file_content)

	if (not len(info_file_split) == 4 or not info_file_match):
		raise IOError("Invalid info file at {}".format(INFO_FILE_PATH))

	# Version as expected?
	parsed_version = int(info_file_match.group(1))
	if parsed_version != PROTOCOL_VERSION:
		raise IOError("Unexpected protocol version {}, expected {}".format(parsed_version, PROTOCOL_VERSION))

	# Hash matches?
	parsed_hash = info_file_match.group(3)
	protocol_file_hash = _get_protocol_hash()
	if parsed_hash != protocol_file_hash:
		raise IOError("The info file contains a hash that does not correspond to the actual protocol file.\n"
			+ "Expected: {}".format(protocol_file_hash))


def update_info_file() -> None:
	""" Update the info file with the current time and a new protocol file hash. """

	content = "work-time-protocol/protocol-v{}/last-edit:{}/hash:{}\n".format(
		PROTOCOL_VERSION,
		dt.datetime.now().strftime(TIME_FORMAT),
		_get_protocol_hash()
	)

	with open(INFO_FILE_PATH, "w") as info_file:
		info_file.write(content)


### Protocol container classes ###


class ProtocolMeta(object):
	def get_path(self) -> str:
		""" Access the path to this object's file system element. """
		raise NotImplementedError

	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries in this object's range. """
		raise NotImplementedError


class ProtocolDay(ProtocolMeta):
	""" Container for a protocol day. Ensures validity on creation. """

	def __init__(self, year: int, month: int, day: int):
		""" Ctor. """
		self.year = year
		self.month = month
		self.day = day

		# Ensure validity of date and path
		_verify_date_arguments(year=year, month=month, day=day)
		if not os.path.lexists(self.get_path()):
			raise IOError("This ProtocolDay is invalid; no file found at {}".format(self.get_path()))


	def get_path(self) -> str:
		""" Access the path to this day's file. """
		return _get_path_for(year=self.year, month=self.month, day=self.day)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries on this day. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []

		with open(self.get_path(), "r") as protocol_file:
			reader = csv.reader(protocol_file)
			for row in reader:
				entries.append(_parse_protocol_row(row))

		return entries


class ProtocolMonth(ProtocolMeta):
	""" Container for a protocol month. """

	def __init__(self, year: int, month: int, days_p: Dict[int, ProtocolDay]):
		""" Ctor. """
		self.year = year
		self.month = month
		self.days_p = days_p


	def get_path(self) -> str:
		""" Access the path to this month's directory. """
		return _get_path_for(year=self.year, month=self.month)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries from this month. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for dp in self.days_p.values():
			entries.extend(dp.get_entries())

		return entries


class ProtocolYear(ProtocolMeta):
	""" Container for a protocol year. """

	def __init__(self, year: int, months_p: Dict[int, ProtocolMonth]):
		""" Ctor. """
		self.year = year
		self.months_p = months_p


	def get_path(self) -> str:
		""" Access the path to this year's directory. """
		return _get_path_for(year=self.year)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries from this year. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for mp in self.months_p.values():
			entries.extend(mp.get_entries())

		return entries


class Protocol(ProtocolMeta):
	""" Container for the protocol. """

	def __init__(self, years_p: Dict[int, ProtocolYear]):
		""" Ctor. """
		self.years_p = years_p

	def get_path(self) -> str:
		""" Access the path to the protocol. """
		return _get_path_for()

	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries in the protocol. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for yp in self.years_p.values():
			entries.extend(yp.get_entries())

		return entries


### Protocol and info I/O ###


def _add_new_protocol_entry(start_time: dt.datetime, end_time: dt.datetime) -> None:
	"""
	Add the given elements to the end of the protocol file.
	Checks validity of the info file and updates it after write.

	Side-effects: In case of an error, print the corresponding error message and exit.
	"""

	if end_time <= start_time:
		raise ValueError("End time is not after start time!")

	if start_time.date() != end_time.date():
		raise ValueError("Start and end lie on different dates!")

	_ensure_cwd_exists()
	file_path = _get_current_protocol_file_path()

	with open(file_path, "a") as protocol_file:
		fmt = lambda d: d.strftime(TIME_FORMAT)
		protocol_writer = csv.writer(protocol_file)
		protocol_writer.writerow([fmt(start_time), fmt(end_time)])

	# Update the edit time and hash
	update_info_file()


def _get_protocol_hash() -> str:
	""" Return a has hex digest representing the protocol. """

	content = ""
	protocol:Protocol = _load_protocol()
	# Hash all entries
	for entry in protocol.get_entries():
		entry_strs = [x.strftime(TIME_FORMAT) for x in entry]
		content += ",".join(entry_strs)

	return hashlib.md5(content.encode("utf-8")).hexdigest()


### Protocol access (high level) ###


def _load_protocol() -> Protocol:
	""" Load all ProtocolEntry objects (lazily). """

	years:List[int] = _list_protocol_years()
	years_p:Dict[int, ProtocolYear] = _load_protocol_from_years(years)
	return Protocol(years_p=years_p)


def _load_protocol_from_years(years: List[int]) -> Dict[int, ProtocolYear]:
	""" Load ProtocolEntry objects for all given years (lazily). """

	result = {}
	for year in years:
		result[year] = _load_protocol_year(year=year)
	return result


def _load_protocol_year(year: int) -> ProtocolYear:
	""" Load protocol for the given year (lazily). """

	months:List[int] = _list_protocol_months(year)
	months_p:Dict[int, ProtocolMonth] = _load_protocol_from_months(year, months)
	return ProtocolYear(year=year, months_p=months_p)


def _load_protocol_from_months(year: int, months: List[int]) -> Dict[int, ProtocolMonth]:
	""" Load ProtocolEntry objects for all given months (lazily). """

	result = {}
	for month in months:
		result[month] = _load_protocol_month(year=year, month=month)
	return result


def _load_protocol_month(year: int, month: int) -> ProtocolMonth:
	""" Load protocol for the given month (lazily). """

	days:List[int] = _list_protocol_days(year, month)
	days_p:Dict[int, ProtocolDay] = _load_protocol_from_days(year, month, days)
	return ProtocolMonth(year=year, month=month, days_p=days_p)


def _load_protocol_from_days(year: int, month: int, days: List[int]) -> Dict[int, ProtocolDay]:
	""" Load protocol for the given days (lazily). """

	result = {}
	for day in days:
		result[day] = _load_protocol_day(year=year, month=month, day=day)
	return result


def _load_protocol_day(year: int, month: int, day: int) -> ProtocolDay:
	""" Load protocol for the given day (lazily). """
	return ProtocolDay(year=year, month=month, day=day)


### File system I/O (low level) ###


def _ensure_protocol_dir_exists() -> None:
	""" Ensure the protocol directory exists and create it if it doesn't. """

	if not os.path.lexists(PROTOCOL_DIRECTORY):
		print("Initialized the directory {}".format(PROTOCOL_DIRECTORY))
	elif not os.path.isdir(PROTOCOL_DIRECTORY):
		raise IOError("Protocol directory path is taken by a file; please delete it.")

	os.makedirs(PROTOCOL_DIRECTORY, exist_ok=True)


def _ensure_cwd_exists() -> None:
	""" Ensure the current working directory (protocol/year/month) exists. """
	os.makedirs(_get_path(), exist_ok=True)


def _get_current_protocol_file_path() -> str:
	""" Return the full path to the current protocol file. """
	return _get_path(dt.datetime.now().day)


def _get_path(day:int = None) -> str:
	""" Return the current working directory in the form of ".work/2019/12". """
	now = dt.datetime.now()
	return _get_path_for(year=now.year, month=now.month, day=day)


def _get_path_for(year:int = None, month:int = None, day:int = None) -> str:
	""" Return the file name of the protocol file containing the given day. """

	_verify_date_arguments(year, month, day)

	year_dir:str = str(year) if year is not None else ""
	month_dir:str = str(month) if month is not None else ""
	day_file:str = _get_protocol_file_name(day) if day is not None else ""

	return os.path.join(PROTOCOL_DIRECTORY, year_dir, month_dir, day_file)


def _get_protocol_file_name(day: int) -> str:
	""" Return the file name of the protocol file containing the given day. """
	return "{}.{}".format(day, PROTOCOL_FILE_EXTENSION)


### Protocol access ###


def _parse_protocol_row(entry: List[str]) -> Tuple[dt.datetime, dt.datetime]:
	""" Parse one row of a protocol file in the form of ["start", "end"]. """

	if len(entry) != 2:
		raise ValueError("Number of entries in protocol line does not match the expected number of 2")

	start, end = entry
	fmt = lambda x: dt.datetime.strptime(x, TIME_FORMAT)
	return (fmt(start), fmt(end))


def _list_protocol_years() -> List[int]:
	""" Return a list of all years in the protocol directory. """

	protocol_directory_contents:List[os.DirEntry] = list(os.scandir(PROTOCOL_DIRECTORY))
	return [
		int(dir_entry.name)
		for dir_entry in protocol_directory_contents
		if dir_entry.is_dir() and re.fullmatch(YEAR_DIR_PATTERN, dir_entry.name)
	]


def _list_protocol_months(year: int) -> List[int]:
	""" Return a list of all months in the given year's directory. """

	_verify_date_arguments(year)

	year_dir = _get_path_for(year=year)
	year_directory_contents:List[os.DirEntry] = list(os.scandir(year_dir))
	return [
		int(dir_entry.name)
		for dir_entry in year_directory_contents
		if dir_entry.is_dir() and re.fullmatch(MONTH_DIR_PATTERN, dir_entry.name)
	]


def _list_protocol_days(year: int, month: int) -> List[int]:
	""" Return a list of all days in the given month's directory. """

	_verify_date_arguments(year, month)

	month_dir = _get_path_for(year=year, month=month)
	month_directory_contents:List[os.DirEntry] = list(os.scandir(month_dir))

	result = []
	for dir_entry in month_directory_contents:
		match = re.fullmatch(DAY_FILE_PATTERN, dir_entry.name)
		if dir_entry.is_file() and match:
			result.append(int(match.group(1)))
	return result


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
