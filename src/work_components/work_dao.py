#!/usr/bin/env python3

""" The DAO for the work module. """

import datetime as dt
import hashlib
import os
import pathlib
import re
from typing import Dict, List, Optional, Tuple

from work_components import util
from work_components.consts import (
    DAY_FILE_PATTERN,
    INFO_FILE_NAME,
    INFO_FILE_PATTERN,
    MONTH_DIR_PATTERN,
    PROTOCOL_DIRECTORY_NAME,
    PROTOCOL_FILE_EXTENSION,
    PROTOCOL_VERSION,
    RUN_FILE_NAME,
    DATETIME_FORMAT,
    YEAR_DIR_PATTERN,
)
from work_components.container import (
    Protocol,
    ProtocolDay,
    ProtocolMeta,
    Record,
)


class WorkDao(object):

    # work_directory (see work_components/consts.py)
    # |- info.winf
    # |- running.wtime
    # |- records/
    #    |- 2019/ ...
    def __init__(self, work_directory: str):
        self.work_directory = work_directory
        self.info_file_path = os.path.join(self.work_directory, INFO_FILE_NAME)
        self.run_file_path = os.path.join(self.work_directory, RUN_FILE_NAME)
        self.protocol_directory = os.path.join(
            self.work_directory, PROTOCOL_DIRECTORY_NAME
        )

        # Important: We only parse here, as verification needs to be skippable for maintenance.
        self.ifile_protocol_version: int
        self.ifile_edit_date: dt.datetime
        self.ifile_protocol_hash: str
        self.ifile_protocol_version, self.ifile_edit_date, self.ifile_protocol_hash = self._parse_info_file()

    ### Interface ###

    def start_run(self, start_time: dt.datetime) -> None:
        """ Start a run at the given time. Raises on invalid operation. """

        if os.path.lexists(self.run_file_path):
            raise IOError(f'File "{self.run_file_path}" exists already! Could not create.')

        with open(self.run_file_path, "w") as time_file:
            time_file.write(start_time.strftime(DATETIME_FORMAT))

    def stop_run(self, end_time: dt.datetime, category: str, message: str) -> None:
        """ Stop a run at the given time. Raises on invalid operation. """

        start_time = self.get_start_time()
        if start_time is None:
            raise RuntimeError("Tried to stop, but no run is active!")

        self.add_protocol_entry(start_time, end_time, category, message)
        os.remove(self.run_file_path)

    def add_protocol_entry(
        self, start_time: dt.datetime, end_time: dt.datetime, category: str, message: str
    ) -> None:
        """
		Add the given elements to the end of the protocol file.
		Checks validity of the info file and updates it after write.
		"""

        if not start_time < end_time:
            raise ValueError("End time is not after start time!")

        if start_time.date() != end_time.date():
            raise ValueError("Start and end lie on different dates!")

        if self.has_entry(start_time=start_time, end_time=end_time):
            raise RuntimeError("Given time(s) overlap with existing protocol entry")

        # Both start and end lie on the same day, so we can just use one date
        their_date: dt.date = start_time.date()

        protocol_day: ProtocolDay = self._load_protocol_date(their_date)

        protocol_day.add(Record(
            start=start_time,
            end=end_time,
            category=category,
            message=message,
        ))

        # Update the edit time and hash
        self.update_info_file()

    def cancel_run(self) -> None:
        """ Cancel any currently active run. """
        os.remove(self.run_file_path)

    def run_active(self) -> bool:
        """ Convenience function to check if a run is active. """
        return self.get_start_time() != None

    def get_start_time(self) -> Optional[dt.datetime]:
        """
		Try to retrieve the start time from the run file.

		Returns: None if no run is active.
		"""

        if not os.path.lexists(self.run_file_path):
            return None

        content = None
        with open(self.run_file_path, "r") as run_file:
            content = run_file.read()

        try:
            return dt.datetime.strptime(content, DATETIME_FORMAT)
        except ValueError:
            raise IOError(
                f"Invalid run file! Please delete or fix. (Path: {self.run_file_path})"
            )

    def has_entry(self, start_time: dt.datetime, end_time: dt.datetime = None) -> bool:
        """ Check whether an existing entry overlaps the given time. """

        # Minimum run length: 15 minutes
        end_time = end_time or start_time + dt.timedelta(minutes=15)

        start_date: dt.date = start_time.date()
        end_date: dt.date = end_time.date()

        if start_date > end_date:
            raise ValueError("Start date lies after end date!")

        current_date: dt.date = start_date
        protocol_days: List[ProtocolDay] = []
        # Add all days covered by start and end time.
        while current_date <= end_date:
            protocol_days.append(self._load_protocol_date(current_date))
            current_date += dt.timedelta(days=1)

        # There may not be any entry on any day overlapping any part of the given slot
        for protocol_day in protocol_days:
            for record in protocol_day.entries:
                # "Touching" of entries (so start_time == existing_end or end_time == existing_start) is allowed
                if start_time < record.end and end_time > record.start:
                    return True

        return False

    def get_entries(
        self,
        date: Optional[dt.date] = None,
        range: Optional[Tuple[dt.date, dt.date]] = None,
    ) -> List[Record]:
        """
		Load stored entries (excluding a possible active run).
		Entries are sorted and overlap-free.

        You may optionally define either one of the optional parameters (but not both):

        : date :  Load a date.

        : range : Load a range.
		"""

        if date is not None and range is not None:
            raise ValueError("May either specifiy a date or a range, not both.")

        if self.protocol_empty():
            return []

        entries_container: Optional[ProtocolMeta] = None

        # Nothing specified: Load all
        if date is None and range is None:
            entries_container = self._load_protocol()
        # Date specified
        elif date is not None:
            entries_container = self._load_protocol_date(date=date)
        # Range specified
        else:
            raise NotImplementedError()

        return list(entries_container.entries)

    def get_container(self, date: dt.date) -> ProtocolMeta:
        """ Load a ProtocolMeta interface to the entries. """
        return self._load_protocol_date(date)

    def protocol_empty(self) -> bool:
        """ Fast check if the protocol is empty. """
        return not os.path.lexists(self.protocol_directory) or not self._list_protocol_years()

    def ensure_protocol_integrity(self) -> None:
        """
		Check all preconditions for valid file operations.
		- Ensure a valid directory exists, otherwise create it.
		- Check if a protocol exists and the corresponding info file matches it.
		Raises if invalid directory structure or files are found.
		"""

        self._ensure_work_dir_exists()

        years: List[int] = self._list_protocol_years()
        protocol_folders_exist = bool(years)
        protocol: Protocol = self._load_protocol()
        protocols_exist = bool(protocol.entries)

        if protocol_folders_exist and not protocols_exist:
            raise IOError(
                "Protocol folders exist, but they don't contain any protocols. Please clean up the workspace."
            )

        protocol_info_exists = os.path.lexists(self.info_file_path)

        # If no protocols and no info file exist, they can be created safely.
        if not protocols_exist and not protocol_info_exists:
            return

        # If just one exists, something has gone wrong.
        if protocols_exist ^ protocol_info_exists:
            raise IOError(
                "A required file is missing! (Either the protocol or the protocol info file does not exist.)"
            )

        # Version as expected?
        if self.ifile_protocol_version != PROTOCOL_VERSION:
            raise IOError(
                "Unexpected protocol version {}, expected {}".format(
                    self.ifile_protocol_version, PROTOCOL_VERSION
                )
            )
        # Hash matches?
        protocol_file_hash = self._get_protocol_hash()
        if self.ifile_protocol_hash != protocol_file_hash:
            raise IOError(
                "The info file contains a hash that does not correspond to the actual protocol file."
            )

    def _parse_info_file(self) -> Tuple[int, dt.datetime, str]:
        """ Parse and return info file fields. """

        if not os.path.lexists(self.info_file_path):
            return -1, dt.datetime(1900, 1, 1), ""

        with open(self.info_file_path) as info_file:
            info_file_content: str = info_file.read()
            info_file_split: List[str] = info_file_content.split("/")
            info_file_match = re.fullmatch(INFO_FILE_PATTERN, info_file_content)

        if not len(info_file_split) == 4 or not info_file_match:
            raise IOError(f"Invalid info file at {self.info_file_path}")

        parsed_version: int = int(info_file_match.group(1))
        parsed_edit_date: dt.datetime = dt.datetime.strptime(info_file_match.group(2), DATETIME_FORMAT)
        parsed_hash: str = info_file_match.group(3)

        return parsed_version, parsed_edit_date, parsed_hash


    def update_info_file(self) -> None:
        """ Update the info file with the current time and a new protocol file hash. """

        self.ifile_protocol_version = PROTOCOL_VERSION
        self.ifile_edit_date = dt.datetime.now()
        self.ifile_protocol_hash = self._get_protocol_hash()

        content = "work-time-protocol/protocol-v{}/last-edit:{}/hash:{}\n".format(
            self.ifile_protocol_version,
            self.ifile_edit_date.strftime(DATETIME_FORMAT),
            self.ifile_protocol_hash,
        )

        with open(self.info_file_path, "w") as info_file:
            info_file.write(content)

    ### File I/O ###

    def _get_protocol_hash(self) -> str:
        """ Return a has hex digest representing the protocol. """

        content: List[str] = []
        protocol: Protocol = self._load_protocol()
        # Hash all entries
        record: Record
        for record in protocol.entries:
            content.append(repr(record))

        hashbytes: bytes = ";".join(content).encode("utf-8")
        hashdigest: str = hashlib.md5(hashbytes).hexdigest()
        return hashdigest

    ### Protocol access (high level) ###

    def _load_protocol(self) -> Protocol:
        """ Load Protocol (lazily). """
        return Protocol(directory=pathlib.Path(self.protocol_directory))

    def _load_protocol_day(self, year: int, month: int, day: int) -> ProtocolDay:
        """ Load protocol for the given day (lazily). """
        return ProtocolDay(
            date=dt.date(year=year, month=month, day=day),
            path=os.path.join(self.protocol_directory, ProtocolMeta.relative_path(year=year, month=month, day=day)),
        )

    def _load_protocol_date(self, date: dt.date) -> ProtocolDay:
        """ Interface for `_load_protocol_day()`. """
        return self._load_protocol_day(year=date.year, month=date.month, day=date.day)

    ### File system I/O (low level) ###

    def _ensure_work_dir_exists(self) -> None:
        """ Ensure the work and protocol directories exist and create it if it doesn't. """

        for directory in [self.work_directory, self.protocol_directory]:
            if not os.path.lexists(directory):
                print(f"Initialized the directory {directory}")
            elif not os.path.isdir(directory):
                raise IOError(
                    f"Directory path {directory} is taken by a file; please delete it."
                )

        # Nested creation (creates all parent directories, too)
        os.makedirs(self.protocol_directory, exist_ok=True)

    ### Protocol access ###

    def _list_protocol_years(self) -> List[int]:
        """ Return a list of all years in the protocol directory. """

        protocol_directory_contents: List[os.DirEntry] = list(
            os.scandir(self.protocol_directory)
        )
        return [
            int(dir_entry.name)
            for dir_entry in protocol_directory_contents
            if dir_entry.is_dir() and re.fullmatch(YEAR_DIR_PATTERN, dir_entry.name)
        ]
