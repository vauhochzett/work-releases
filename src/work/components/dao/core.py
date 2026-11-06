"""The DAO for the work module."""

import dataclasses
import datetime as dt
import json
import pathlib
import sys
import textwrap
from itertools import groupby
from types import SimpleNamespace

from work.components import dt_format, migrate, util
from work.components.consts import (
    DATETIME_FORMAT,
    INFO_FILE_NAME,
    PROTOCOL_DIRECTORY_NAME,
    RECESS_VERSION,
    RECORDS_VERSION,
    RUN_FILE_NAME,
    VERSION,
)
from work.components.container import (
    Protocol,
    ProtocolDay,
    ProtocolMeta,
    Record,
)
from work.components.timestamps import Timestamp


class WorkDao:
    """DAO for the work directory and its children."""

    # work_directory        self.work_directory
    # |- info.winf          self.info_file
    # |- running.wtime      self.run_file
    # |- records/           self.records_directory
    #    |- 2019/ ...       –
    #    |- ...             –
    # |- vacations/         –
    #    |- 2021.wvac       –
    #    |- ...             –
    #
    # (see work.components/consts.py)
    def __init__(self, work_directory: pathlib.Path):
        self.work_directory: pathlib.Path = work_directory
        self.info_file: WorkDao.InfoFileDao = WorkDao.InfoFileDao(
            self.work_directory.joinpath(INFO_FILE_NAME)
        )
        self.run_file: WorkDao.RunFileDao = WorkDao.RunFileDao(
            self.work_directory.joinpath(RUN_FILE_NAME)
        )
        self.records_directory: pathlib.Path = self.work_directory.joinpath(
            PROTOCOL_DIRECTORY_NAME
        )

        # Accessor (does not load entries)
        self._protocol = Protocol(directory=self.records_directory)

        # We assume existence of the root directory in many operations.
        self._ensure_work_dir_exists()

    ### <MIGRATE-midnight> To be removed in v1.3 ###

    def migrate_records_touching_midnight(self, end_lower_bound: Timestamp):
        """Extend records touching midnight to end at 24:00."""
        migrate.noop_records_midnight()

        print("Extending records...")

        # Iterate complete protocol
        pday: ProtocolDay
        for pday in self._protocol.days:
            relative_bound: dt.datetime = end_lower_bound.combined(pday.date)
            assert relative_bound.date() == pday.date

            if not pday.entries:
                continue
            last = pday.entries[-1]
            midnight = (last.start + dt.timedelta(days=1)).replace(hour=0, minute=0)
            if last.end < relative_bound or last.end >= midnight:
                continue

            edited = dataclasses.replace(last, end=midnight)
            pday.replace(last, edited)
            print(
                f"✔ Edited {pday.date.strftime(dt_format.DATE_FORMAT)}: "
                f"Last entry extended from {dt_format.readable_t(last.end)} "
                f"to {dt_format.readable_t(edited.end, base=edited.start.date())}"
            )

        # Update the edit time
        self.update_info_file()
        print("\nConversion done.")

    ### Interface ###

    def start_run(self, start_time: dt.datetime, force: bool = False) -> None:
        """Start a run at the given time. Raises on invalid operation."""

        if not force and self.run_file.exists():
            raise OSError(
                f'File "{self.run_file.resolve()}" exists already! Could not create.'
            )

        self.run_file.write(start_time)

    def stop_run(
        self, end_time: dt.datetime, category: str, message: str, force: bool = False
    ) -> None:
        """Stop a run at the given time. Raises on invalid operation."""

        start_time = self.get_start_time()
        if start_time is None:
            raise RuntimeError("Tried to stop, but no run is active!")

        self.add_protocol_entry(start_time, end_time, category, message, force)
        self.run_file.unlink()

    def invalid_start_and_end_error(
        self, start_time: dt.datetime, end_time: dt.datetime
    ) -> str | None:
        """Returns an error message if the combination of start and end is invalid."""
        if end_time <= start_time:
            return "end time must be after start time"

        # Ensure that start and end lie at most one calendar day apart.
        if end_time.date() not in [sd := start_time.date(), sd + dt.timedelta(days=1)]:
            return "a run end may not lie more than one calendar day after its start"

        return None

    def add_protocol_entry(
        self,
        start_time: dt.datetime,
        end_time: dt.datetime,
        category: str,
        message: str,
        force: bool = False,
    ) -> None:
        """
        Add the given elements to the end of the protocol file.
        Checks validity of the info file and updates it after write.
        """

        if self.invalid_start_and_end_error(start_time, end_time) is not None:
            raise ValueError("Invalid combination of start and end time!")

        if not force and self.has_entry(start_time=start_time, end_time=end_time):
            raise RuntimeError("Given time(s) overlap with existing protocol entry!")

        # If start end end lie on different dates, the factory splits them up.
        records = Record.split_by_date(start_time, end_time, category, message)

        for record in records:
            protocol_day: ProtocolDay = self._open_protocol_date(record.date)
            protocol_day.add(record=record, force=force)

        # Update the edit time
        self.update_info_file()

    def cancel_run(self) -> None:
        """Cancel any currently active run."""
        self.run_file.unlink()

    def run_active(self) -> bool:
        """Convenience function to check if a run is active."""
        return self.get_start_time() is not None

    def get_start_time(self) -> dt.datetime | None:
        """
        Try to retrieve the start time from the run file.

        Returns: None if no run is active.
        """

        if not self.run_file.exists():
            return None

        return self.run_file.read()

    def has_entry(
        self, start_time: dt.datetime, end_time: dt.datetime | None = None
    ) -> bool:
        """Check whether an existing entry overlaps the given time.

        Raises `ValueError` if the start date lies after the end date."""

        # Minimum run length: 1 minute
        end_time = end_time or start_time + dt.timedelta(minutes=1)

        # Get days and raise ValueError if the start date lies after the end date.
        # We can "forget" that 0:00 also belongs to the previous day (as 24:00),
        # as records from that day end at midnight and can't overlap those today.
        days: list[dt.date] = util.get_period(start_time.date(), end_time.date())

        # "Touching" of entries (so start_time == existing_end or
        # end_time == existing_start) is allowed
        slot = SimpleNamespace(start=start_time, end=end_time)
        return any(
            record.overlaps(slot)
            for day in days
            for record in self._open_protocol_date(day).entries
        )

    def get_entries(
        self,
        date: dt.date | None = None,
    ) -> list[Record]:
        """
        Load stored entries (excluding a possible active run).
        Entries are sorted and overlap-free.

        : date :  Load only the given date.
        """

        entries_container: ProtocolMeta = self._protocol
        if date is not None:
            entries_container = self._open_protocol_date(date=date)

        return list(entries_container.entries)

    def get_container(self, date: dt.date) -> ProtocolMeta:
        """Load a ProtocolMeta interface to the entries."""
        return self._open_protocol_date(date)

    def protocol_empty(self) -> bool:
        """Fast check if the protocol is empty."""
        if not self.records_directory.exists():
            return True
        return self._protocol.empty

    def ensure_protocol_integrity(self) -> None:
        """
        Check all preconditions for valid file operations.

        - Ensure a valid directory exists, otherwise create it.
        - Check if a protocol exists.

        Raises if invalid directory structure or files are found.
        """

        protocols_exist: bool = not self._protocol.empty
        protocol_info_exists: bool = self.info_file.file.exists()

        # If no protocols and no info file exist, they can be created safely.
        if not protocols_exist and not protocol_info_exists:
            return

        # If the info file is missing, something has gone wrong.
        if not protocol_info_exists:
            print(
                textwrap.fill(
                    "Warning: Work info file not found! If you moved to a new "
                    "computer, this is expected. Otherwise, you may want to "
                    'verify your log with "work verify". Recreating...',
                    initial_indent="  ",
                    subsequent_indent="  ",
                ),
                file=sys.stderr,
            )
            self.info_file.update()

        # The reverse case (info file exists, protocol doesn't) is acceptable.

        self.info_file.load()

        # Version as expected?
        if self.info_file.records_version != RECORDS_VERSION:
            raise OSError(
                f"Unexpected records version {self.info_file.records_version}, "
                f"expected {RECORDS_VERSION}"
            )

    def verify_protocol(self) -> None:
        """Try to load all entries to check if there are errors."""
        for year, entries in groupby(self._protocol.entries, key=lambda e: e.date.year):
            print(f"{year}... ", end="", flush=True)
            list(entries)
            print("✓")

    def update_info_file(self) -> None:
        """Update the info file with the current time."""
        self.info_file.update()

    ### Protocol access (high level) ###

    def _open_protocol_date(self, date: dt.date) -> ProtocolDay:
        """Load protocol for the given date (lazily)."""
        return ProtocolDay(
            date=date,
            root_directory=self.records_directory,
        )

    ### File system I/O (low level) ###

    def _ensure_work_dir_exists(self) -> None:
        """Ensure the work and protocol directories exist and create it if it doesn't."""

        directory: pathlib.Path
        for directory in [self.work_directory, self.records_directory]:
            if not directory.exists():
                print(
                    f"Initialized the directory {directory.resolve()}", file=sys.stderr
                )
            elif not directory.is_dir():
                raise OSError(
                    f"Directory path {directory.resolve()} is taken by a file; please delete it."
                )

        # Nested creation (creates all parent directories, too)
        self.records_directory.mkdir(parents=True, exist_ok=True)

    ### Low level classes ###

    class InfoFileDao:
        """DAO for the info file. Used for grouping of functionality."""

        def __init__(self, file: pathlib.Path) -> None:
            self.file: pathlib.Path = file
            self.program_version: str = VERSION
            self.records_version: int = RECORDS_VERSION
            self.recess_version: int = RECESS_VERSION

            if self.file.exists():
                self.load()

        def load(self) -> None:
            """Load and store info file contents."""

            info_file_text: str = self.file.read_text(encoding="utf-8")
            info_file_content = json.loads(info_file_text)

            self.program_version = info_file_content["program version"]
            self.records_version = info_file_content["records format version"]

            # <MIGRATE-info-file> Added in v1.2, to be removed in v1.4 #
            # Explanation: This key did not previouusly exist, which we temporarily allow.
            if "recess format version" in info_file_content:
                self.recess_version = info_file_content["recess format version"]

        def update(self) -> None:
            """Update internal versions. Then, write to disk with a new update time."""

            self.program_version = VERSION
            self.records_version = RECORDS_VERSION
            self.recess_version = RECESS_VERSION

            info_file_content: dict = {
                "program version": self.program_version,
                "records format version": self.records_version,
                "recess format version": self.recess_version,
                "last update": dt.datetime.now().strftime(DATETIME_FORMAT),
            }

            info_file_text: str = json.dumps(
                info_file_content, indent="\t", ensure_ascii=False
            )
            self.file.write_text(info_file_text, encoding="utf-8", newline="\n")

    class RunFileDao:
        """DAO for the run file, useful for caching."""

        def __init__(self, file: pathlib.Path) -> None:
            self.file: pathlib.Path = file
            self.cache: dt.datetime | None = None

        def exists(self) -> bool:
            """Direct interface to file.exists()"""
            return self.file.exists()

        def resolve(self) -> pathlib.Path:
            """Direct interface to file.resolve()"""
            return self.file.resolve()

        def unlink(self) -> None:
            """Direct interface to file.unlink()"""
            self.file.unlink()
            self.cache = None

        def write(self, start_time: dt.datetime) -> None:
            """Wrapper for file.write_text()"""
            self.file.write_text(
                start_time.strftime(DATETIME_FORMAT), encoding="utf-8", newline="\n"
            )
            self.cache = start_time

        def read(self) -> dt.datetime:
            """
            Wrapper for file.read_text() and strptime(content).

            Utilizes cached file content if available.
            """
            if self.cache is not None:
                return self.cache

            content: str = self.file.read_text(encoding="utf-8")

            try:
                self.cache = dt.datetime.strptime(content.strip(), DATETIME_FORMAT)
                return self.cache
            except ValueError as val_error:
                raise OSError(
                    f"Invalid run file! Please delete or fix. (Path: {self.resolve()})"
                ) from val_error
