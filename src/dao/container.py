#!/usr/bin/env python3
# encoding=utf-8

""" Protocol wrappers """

import csv
import datetime as dt
import os
from typing import List, Iterator, Tuple, Dict, Optional

from dao import util


### Protocol container classes ###


class ProtocolMeta(object):

	def __init__(self):
		self.path = "NOT_DEFINED"
		raise NotImplementedError()

	def get_path(self) -> str:
		""" Access the path to this object's file system element. """
		return self.path

	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries in this object's range. """
		raise NotImplementedError()


class ProtocolDay(ProtocolMeta):
	""" Container for a protocol day. Ensures validity on creation. """

	def __init__(self, year: int, month: int, day: int, path: str):
		""" Ctor. """
		self.year = year
		self.month = month
		self.day = day
		self.path = path

		util._verify_date_arguments(year=year, month=month, day=day)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries on this day. """

		if not os.path.lexists(self.get_path()):
			return []

		entries:List[Tuple[dt.datetime, dt.datetime]] = []

		with open(self.get_path(), "r") as protocol_file:
			reader = csv.reader(protocol_file)
			for row in reader:
				entries.append(util._parse_protocol_row(row))

		return entries


class ProtocolMonth(ProtocolMeta):
	""" Container for a protocol month. """

	def __init__(self, year: int, month: int, days_p: Dict[int, ProtocolDay], path: str):
		""" Ctor. """
		self.year = year
		self.month = month
		self.days_p = days_p
		self.path = path

		util._verify_date_arguments(year=year, month=month)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries from this month. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for dp in self.days_p.values():
			entries.extend(dp.get_entries())

		return entries


class ProtocolYear(ProtocolMeta):
	""" Container for a protocol year. """

	def __init__(self, year: int, months_p: Dict[int, ProtocolMonth], path: str):
		""" Ctor. """
		self.year = year
		self.months_p = months_p
		self.path = path

		util._verify_date_arguments(year=year)


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries from this year. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for mp in self.months_p.values():
			entries.extend(mp.get_entries())

		return entries


class Protocol(ProtocolMeta):
	""" Container for the protocol. """

	def __init__(self, years_p: Dict[int, ProtocolYear], path: str):
		""" Ctor. """
		self.years_p = years_p
		self.path = path


	def get_entries(self) -> List[Tuple[dt.datetime, dt.datetime]]:
		""" Access the entries in the protocol. """

		entries:List[Tuple[dt.datetime, dt.datetime]] = []
		for yp in self.years_p.values():
			entries.extend(yp.get_entries())

		return entries
