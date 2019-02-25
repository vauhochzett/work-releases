#!/usr/bin/env python3
# encoding=utf-8

""" Protocol wrappers """

import csv
import datetime as dt
import os
from typing import List, Iterator, Tuple, Dict, Optional

from dao import util
from dao.consts import TIME_FORMAT


### Record container classes ###


class Record(object):
	""" A protocol record. """

	def __init__(self, start:dt.datetime, end:dt.datetime):
		self.start = start
		self.end = end


	def get_minutes(self) -> float:
		""" Return the total minutes in this record. """
		return util.minutes_difference(start=self.start, end=self.end)


	def to_protocol_row(self) -> List[str]:
		""" Create a row for a protocol file from this record. """
		format = lambda d: d.strftime(TIME_FORMAT)
		return [format(self.start), format(self.end)]


	@staticmethod
	def from_protocol_row(row: List[str]): # mypy doesn't support self-references here
		""" Parse one row of a protocol file in the form of ["start", "end"] and return a Record. """
		start, end = row
		parse = lambda x: dt.datetime.strptime(x, TIME_FORMAT)
		return Record(start=parse(start), end=parse(end))


### Protocol container classes ###


class ProtocolMeta(object):

	def __init__(self):
		self._path = "NOT_DEFINED"
		raise NotImplementedError()

	def get_path(self) -> str:
		""" Access the path to this object's file system element. """
		return self._path

	def get_entries(self) -> List[Record]:
		""" Access the entries in this object's range. """
		raise NotImplementedError()

	def add_entry(self, start:dt.datetime, end:dt.datetime) -> None:
		""" Store a new entry in this object. """
		raise NotImplementedError()

	def flush(self) -> None:
		""" Ensure that the cache is flushed to disk. """
		raise NotImplementedError()


class ProtocolDay(ProtocolMeta):
	""" Container for a protocol day. Ensures validity on creation. """

	def __init__(self, year: int, month: int, day: int, path: str):
		""" Ctor. """
		self.year = year
		self.month = month
		self.day = day
		self._path = path

		util.verify_date_arguments(year=year, month=month, day=day)


	def get_entries(self) -> List[Record]:
		""" Access the entries on this day. """

		if not os.path.lexists(self.get_path()):
			return []

		entries:List[Record] = []

		with open(self.get_path(), "r") as protocol_file:
			reader = csv.reader(protocol_file)
			for row in reader:
				record = Record.from_protocol_row(row)
				entries.append(record)

		return entries


	def add_entry(self, start:dt.datetime, end:dt.datetime):
		""" Store a new entry on disk. Rewrites the file. """

		if start.date() != self._date() or end.date() != self._date():
			raise IOError("Given start or end time lie on a different day!")

		entries:List[Record] = self.get_entries()
		entries.append(Record(start=start, end=end))
		entries_processed:List[Record] = sort_and_merge(entries)

		# Ensure a protocol directory exists only when actually writing to it
		os.makedirs(os.path.dirname(self.get_path()), exist_ok=True)

		with open(self.get_path(), "w") as protocol_file:
			protocol_writer = csv.writer(protocol_file)
			for record in entries_processed:
				row:List[str] = record.to_protocol_row()
				protocol_writer.writerow(row)


	def flush(self) -> None:
		""" Ensure that the cache is flushed to disk. """
		# Currently, no caching is implemented
		pass


	def _date(self) -> dt.date:
		return dt.date(year=self.year, month=self.month, day=self.day)


class ProtocolMonth(ProtocolMeta):
	""" Container for a protocol month. """

	def __init__(self, year: int, month: int, days_p: Dict[int, ProtocolDay], path: str):
		""" Ctor. """
		self.year = year
		self.month = month
		self.days_p = days_p
		self._path = path

		util.verify_date_arguments(year=year, month=month)


	def get_entries(self) -> List[Record]:
		""" Access the entries from this month. """

		entries:List[Record] = []
		for dp in self.days_p.values():
			entries.extend(dp.get_entries())

		return entries


class ProtocolYear(ProtocolMeta):
	""" Container for a protocol year. """

	def __init__(self, year: int, months_p: Dict[int, ProtocolMonth], path: str):
		""" Ctor. """
		self.year = year
		self.months_p = months_p
		self._path = path

		util.verify_date_arguments(year=year)


	def get_entries(self) -> List[Record]:
		""" Access the entries from this year. """

		entries:List[Record] = []
		for mp in self.months_p.values():
			entries.extend(mp.get_entries())

		return entries


class Protocol(ProtocolMeta):
	""" Container for the protocol. """

	def __init__(self, years_p: Dict[int, ProtocolYear], path: str):
		""" Ctor. """
		self.years_p = years_p
		self._path = path


	def get_entries(self) -> List[Record]:
		""" Access the entries in the protocol. """

		entries:List[Record] = []
		for yp in self.years_p.values():
			entries.extend(yp.get_entries())

		return entries


def sort_and_merge(entries:List[Record]) -> List[Record]:
	""" Sort the given entries based on their start time and merge touching and overlapping entries. """

	# Intentionally create a copy
	entries = sorted(entries, key=lambda entry: entry.start)
	result:List[Record] = []

	# Merging requires a base entry
	result.append(entries[0])
	last_insert:int = 0
	# Iterate the rest
	for i in range(1, len(entries)):
		start, end = entries[i].start, entries[i].end
		last_start, last_end = result[last_insert].start, result[last_insert].end

		if end <= last_start:
			raise RuntimeError("Invalid sorting")

		if start < last_end:
			print("Warning – detected overlapping entries in protocol! Merging...")

		# "Touch" or overlap -> Merge
		if start <= last_end:
			result[last_insert] = Record(min((last_start, start)), max((last_end, end)))
			continue

		# Normal case: Append new entry and increment
		result.append(Record(start, end))
		last_insert += 1

	return result
