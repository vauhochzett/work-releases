#!/usr/bin/env python3
# encoding=utf-8

""" The DAO for the runtime configuration file. """

import datetime as dt
import json
import os
from typing import List, Tuple, Dict, Optional, IO

from components.consts import RC_FILE_PATH, DATE_FORMAT


class RC(object):

	reduced_hour_days_k = "reduced_hour_days"

	def __init__(self):
		self.reduced_hour_days:Dict[dt.date, float] = {}


	def _dump(self, rc_file:IO) -> None:
		""" Write this RC to file. """

		# Convert data to JSON-formattable dict
		data:Dict = {
			RC.reduced_hour_days_k : {
				d.strftime(DATE_FORMAT) : h
				for (d, h) in self.reduced_hour_days.items()
			}
		}
		RC._ensure_dict_correctness(data)

		json.dump(data, rc_file, indent="\t")


	def _load(self, rc_file:IO) -> None:
		""" Load an RC from file. """

		data = json.load(rc_file)
		RC._ensure_dict_correctness(data)

		self.reduced_hour_days = {
			dt.datetime.strptime(date_str, DATE_FORMAT).date() : hours
			for date_str, hours in data[RC.reduced_hour_days_k].items()
		}


	@staticmethod
	def create_rc_file() -> None:
		""" Create a RC file with default values. """

		if os.path.lexists(RC_FILE_PATH):
			raise FileExistsError()

		# Create RC with default values
		rc = RC()
		rc.reduced_hour_days = {
			dt.date(2019,  1,  1) : 0.0,
			dt.date(2019,  1,  6) : 0.0,
			dt.date(2019,  3,  5) : 4.0,
			dt.date(2019,  4, 19) : 0.0,
			dt.date(2019,  4, 22) : 0.0,
			dt.date(2019,  5,  1) : 0.0,
			dt.date(2019,  5, 30) : 0.0,
			dt.date(2019,  6, 10) : 0.0,
			dt.date(2019,  6, 20) : 0.0,
			dt.date(2019,  8, 15) : 0.0,
			dt.date(2019, 10,  3) : 0.0,
			dt.date(2019, 11,  1) : 0.0,
			dt.date(2019, 12, 24) : 0.0,
			dt.date(2019, 12, 25) : 0.0,
			dt.date(2019, 12, 26) : 0.0,
			dt.date(2019, 12, 31) : 0.0,
		}

		with open(RC_FILE_PATH, "w") as rc_file:
			rc._dump(rc_file)

		print("RC file created at {}".format(RC_FILE_PATH))


	@staticmethod
	def load_rc(): # -> RC
		""" Load a RC. If any RC file exists, retrieve it. """

		if not os.path.lexists(RC_FILE_PATH):
			raise FileNotFoundError("No RC file found.")

		rc = RC()
		with open(RC_FILE_PATH, "r") as rc_file:
			rc._load(rc_file)
		return rc


	@staticmethod
	def path() -> str:
		""" Return the RC file path. """
		return RC_FILE_PATH


	@staticmethod
	def _ensure_dict_correctness(data:Dict) -> None:
		""" Ensure that the dict is fit for JSON (de)serialization. Raises if not. """

		expected_keys:List[str] = [RC.reduced_hour_days_k]
		for k in expected_keys:
			if k not in data:
				raise KeyError("Missing expected key {}".format(k))

		# Keys in either expected or dict, but NOT both
		non_overlapping_keys = set(data.keys()).symmetric_difference(expected_keys)
		if len(non_overlapping_keys) != 0:
			raise KeyError("Unexpected key(s): {}".format(non_overlapping_keys))

		pop_key = lambda l, k: l.pop(l.index(k))

		r_h_d = data[pop_key(expected_keys, RC.reduced_hour_days_k)]
		date_str:str
		hours:float
		for date_str, hours in r_h_d.items():
			try:
				dt.datetime.strptime(date_str, DATE_FORMAT)
			except ValueError:
				raise ValueError("Invalid value for date: {}".format(date_str))
			if type(hours) is not float or hours < 0.0 or hours > 8.0:
				raise IOError("Invalid value for hours: {}".format(hours))

		if len(expected_keys) > 0:
			raise RuntimeError("Missed a key!")
