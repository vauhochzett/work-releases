#!/usr/bin/env python3

""" The DAO for the runtime configuration file. """

import datetime as dt
import io
import json
import os
from typing import IO, Dict, List, Optional, Tuple

from work_components.consts import DATE_FORMAT, RC_FILE_PATH

# When a new key is to be added:
# - Add key string as class variable
# - Add object to __init__()
# - Add to _dump(), _load()
# - Implement check in _ensure_dict_correctness()
# - Add example data to create_rc_file()
# In work.py:
# - Add actual functionality related to the configuration
# - (optional) Add verification to verify_configuration()
# - (optional) Add see target to see()


TIME_FORMAT = "%H:%M"


class RCError(IOError):
    def __init__(self, msg):
        super().__init__("RC file erroneous! {}".format(msg))


class RC(object):

    reduced_hour_days_k = "reduced_hour_days"
    autopause_k = "automatic_lunch_break"
    ap_start_k = "start"
    ap_end_k = "end"
    ap_time_keys = [ap_start_k, ap_end_k]

    def __init__(self):
        self.reduced_hour_days: Dict[dt.date, float] = {}
        self.autopause: Optional[Dict[str, dt.time]] = None

    ### Data access ###

    def get_autopause_times_today(self) -> Tuple[dt.datetime, dt.datetime]:
        """
		Returns the autopause times formatted as datetime objects.
		Raises if not set!
		"""

        pause_start: dt.time
        pause_end: dt.time
        pause_start, pause_end = self.get_autopause_times()

        pause_start_dt: dt.datetime
        pause_end_dt: dt.datetime
        pause_start_dt, pause_end_dt = [
            dt.datetime.combine(dt.date.today(), t) for t in [pause_start, pause_end]
        ]

        return (pause_start_dt, pause_end_dt)

    def get_autopause_times_strf(self, time_format: str) -> Tuple[str, str]:
        """
		Returns the autopause times formatted as strings accordingto the given format string.
		Raises if not set!
		"""

        pause_start: dt.time
        pause_end: dt.time
        pause_start, pause_end = self.get_autopause_times()

        pause_start_str: str
        pause_end_str: str
        pause_start_str, pause_end_str = [
            t.strftime(time_format) for t in [pause_start, pause_end]
        ]

        return (pause_start_str, pause_end_str)

    def get_autopause_times(self) -> Tuple[dt.time, dt.time]:
        """
		Retrieves the autopause times.
		Raises if not set!
		"""

        if self.autopause is None:
            raise RuntimeError("Tried to retrieve autopause times that were not set!")

        pause_start: dt.time = self.autopause[RC.ap_start_k]
        pause_end: dt.time = self.autopause[RC.ap_end_k]
        return (pause_start, pause_end)

    ### I/O ###

    def _dump(self, rc_file: IO) -> None:
        """ Write this RC to file. """

        # Convert data to JSON-formattable dict
        data: Dict = {
            RC.reduced_hour_days_k: {
                d.strftime(DATE_FORMAT): h for (d, h) in self.reduced_hour_days.items()
            },
            RC.autopause_k: (
                None
                if self.autopause is None
                else {k: v.strftime(TIME_FORMAT) for (k, v) in self.autopause.items()}
            ),
        }
        RC._ensure_dict_correctness(data)

        json.dump(data, rc_file, indent="\t")

    def _load(self, rc_file: IO) -> None:
        """ Load an RC from file. """

        data = json.load(rc_file)
        RC._ensure_dict_correctness(data)

        self.reduced_hour_days = {
            dt.datetime.strptime(date_str, DATE_FORMAT).date(): hours
            for date_str, hours in data[RC.reduced_hour_days_k].items()
        }

        if data[RC.autopause_k] is None:
            self.autopause = data[RC.autopause_k]
        else:
            self.autopause = {
                k: dt.datetime.strptime(v, TIME_FORMAT).time()
                for k, v in data[RC.autopause_k].items()
            }

    @staticmethod
    def create_rc_file() -> None:
        """ Create a RC file with minimum required values. """

        if os.path.lexists(RC_FILE_PATH):
            raise FileExistsError()

        # Create RC with default values
        rc = RC()

        rc.reduced_hour_days = {
            dt.date(dt.date.today().year, 1, 1): 0.0,
        }

        rc.autopause = None

        with open(RC_FILE_PATH, "w") as rc_file:
            rc._dump(rc_file)

        print("RC file created at {}".format(RC_FILE_PATH))

    @staticmethod
    def example_rc_file() -> str:
        """ Create the contents of an example RC file, setting all keys. """

        rc = RC()

        rc.reduced_hour_days = {
            dt.date(2020, 11, 20): 2.0,
        }

        rc.autopause = {
            RC.ap_start_k: dt.time(12, 00),
            RC.ap_end_k: dt.time(13, 00),
        }

        with io.StringIO() as output:
            rc._dump(output)
            return output.getvalue()

    @staticmethod
    def load_rc():  # -> RC
        """ Load a RC. If any RC file exists, retrieve it. If not, creates a basic file. """

        if not os.path.lexists(RC_FILE_PATH):
            RC.create_rc_file()
            print(f"  Please check the file and update according to your needs.\n")

        rc = RC()
        with open(RC_FILE_PATH, "r") as rc_file:
            rc._load(rc_file)
        return rc

    @staticmethod
    def path() -> str:
        """ Return the RC file path. """
        return RC_FILE_PATH

    @staticmethod
    def _ensure_dict_correctness(data: Dict) -> None:
        """ Ensure that the dict is fit for JSON (de)serialization. Raises if not. """

        # TODO this is duplicate code, symmetric difference already checks missing keys
        expected_keys: List[str] = [RC.reduced_hour_days_k, RC.autopause_k]
        for k in expected_keys:
            if k not in data:
                raise RCError("Missing expected key {}".format(k))

        # Keys in either expected or dict, but NOT both
        non_overlapping_keys = set(data.keys()).symmetric_difference(expected_keys)
        if len(non_overlapping_keys) != 0:
            raise RCError("Unexpected key(s): {}".format(non_overlapping_keys))

        pop_key = lambda l, k: l.pop(l.index(k))

        # Verify reduced_hour_days
        r_h_d = data[pop_key(expected_keys, RC.reduced_hour_days_k)]
        date_str: str
        hours: float
        for date_str, hours in r_h_d.items():
            try:
                dt.datetime.strptime(date_str, DATE_FORMAT)
            except ValueError:
                raise RCError(f"Invalid value for date: {date_str}")
            if type(hours) is not float or hours < 0.0 or hours > 8.0:
                raise RCError(f"Invalid value for hours: {hours}")

        # Verify autopause
        ap = data[pop_key(expected_keys, RC.autopause_k)]
        # ap may be None or { "start": ..., "end": ...}
        if ap is not None:
            if list(ap.keys()) != RC.ap_time_keys:
                raise RCError(
                    'Missing key(s) in item "{}"!\n  Expected keys: {}, but got: {}'.format(
                        RC.autopause_k, RC.ap_time_keys, ap
                    )
                )
            try:
                [dt.datetime.strptime(x, TIME_FORMAT) for x in ap.values()]
            except (ValueError, TypeError):
                raise RCError(
                    'Invalid value(s) in item "{}"!\n  Expected format: {}, but got: {}'.format(
                        RC.autopause_k, TIME_FORMAT, ap
                    )
                )

        if len(expected_keys) > 0:
            raise RuntimeError("Missed a key!")

