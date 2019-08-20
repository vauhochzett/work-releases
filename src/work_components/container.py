#!/usr/bin/env python3

""" Protocol wrappers """

import csv
import datetime as dt
import os
from typing import Dict, List, Optional

from work_components import util
from work_components.consts import TIME_FORMAT

### Record container classes ###


class Record(object):
    """ A protocol record. Invariant: start <= end """

    NO_CATEGORY: str = "<uncategorized>"

    def __init__(
        self,
        start: dt.datetime,
        end: dt.datetime,
        category: Optional[str] = None,
        message: Optional[str] = None,
    ):
        if start > end:
            raise ValueError("Record start has to lie before its end")
        self._start = start
        self._end = end
        self._category = category.strip() if category else ""
        self._message = message.strip() if message else ""

    @property
    def start(self) -> dt.datetime:
        return self._start

    @property
    def end(self) -> dt.datetime:
        return self._end

    @property
    def category(self) -> str:
        return self._category

    @property
    def message(self) -> str:
        return self._message

    def get_minutes(self) -> float:
        """ Return the total minutes in this record. """
        return util.minutes_difference(start=self.start, end=self.end)

    def to_protocol_row(self) -> List[str]:
        """ Create a row for a protocol file from this record. """
        format = lambda d: d.strftime(TIME_FORMAT)
        return [
            format(self.start),
            format(self.end),
            self.category,
            self.message,
        ]

    def strftime(self, format_s: str) -> str:
        """ Formatted start and end. """
        return "{} – {}".format(
            self.start.strftime(format_s), self.end.strftime(format_s)
        )

    def strf(self, format_s: str) -> str:
        """ Formatted Record. """
        return '{} ({}) "{}"'.format(
            self.strftime(format_s),
            self.category or Record.NO_CATEGORY,
            self.message,
        )

    def __repr__(self) -> str:
        """ String representation (simple) """
        return "Record(start={!r}, end={!r}, category={!r}, message={!r})".format(
            self.start,
            self.end,
            self.category,
            self.message,
        )

    def __eq__(self, other) -> bool:
        if other is None or type(other) is not Record:
            return False
        return (
            self.start == other.start
            and self.end == other.end
            and self.category == other.category
            and self.message == other.message
        )

    def merge(self, other):
        # type: (Record) -> Record
        """
        Try to merge two records. Can only merge touching or overlapping records that are otherwise identical.

        Raises if the merge is unsuccessful.
        """

        if not (
            self.start <= other.start <= self.end
            or other.start <= self.start <= other.end
        ):
            raise Record.UnmergeableError("Time does not overlap or touch.")

        if not (
            self.category == other.category
            and self.message == other.message
        ):
            raise Record.UnmergeableError("Category or message differ.")

        return Record(
            start=min((self.start, other.start)),
            end=max((self.end, other.end)),
            category=self.category,
            message=self.message,
        )

    @staticmethod
    def from_protocol_row(row):
        # type: (List[str]) -> Record
        """
        Parse one row of a protocol file in the form of
        ["start", "end", "category", "message"].

        <MIGRATE-v2-to-v3> Parsing is more lenient and allows protocol v2 entries of the form ["start", "end"] as well.
        """
        start: str
        end: str
        category: str
        message: str
        if len(row) == 4:
            start, end, category, message = row
        else:
            # <MIGRATE-v2-to-v3> functionality. To be removed!
            start, end = row
            category = message = ""
        parse = lambda x: dt.datetime.strptime(x, TIME_FORMAT)
        return Record(start=parse(start), end=parse(end), category=category, message=message)

    class UnmergeableError(Exception):
        def __init__(self, msg):
            super().__init__(f"Unmergeable records: {msg}")


### Protocol container classes ###


class ProtocolMeta(object):
    def __init__(self):
        self._path = "NOT_DEFINED"
        raise NotImplementedError()

    def migrate(self) -> None:
        """ <MIGRATE-v2-to-v3> Migrate the stored entries from the stored protocol version to the current version. """
        raise NotImplementedError()

    def get_path(self) -> str:
        """ Access the path to this object's file system element. """
        return self._path

    def get_entries(self) -> List[Record]:
        """ Access the entries in this object's range. """
        raise NotImplementedError()

    def add(self, record: Record) -> None:
        """ Add an entry to this object. """
        raise NotImplementedError()

    def remove(self, record: Record) -> None:
        """ Remove a record from the protocol. Raises if it does not exist. """
        raise NotImplementedError()

    def replace(self, record: Record, new_record: Record) -> None:
        """ Replace an entry in this object. """
        raise NotImplementedError()

    def flush(self) -> None:
        """ Ensure that the cache is flushed to disk. """
        raise NotImplementedError()


class ProtocolDay(ProtocolMeta):
    """ Container for a protocol day. Ensures validity on creation. """

    def __init__(self, year: int, month: int, day: int, path: str):
        """ Ctor. """
        util.verify_date_arguments(year=year, month=month, day=day)

        self.year = year
        self.month = month
        self.day = day
        self._path = path

    def migrate(self) -> None:
        """ <MIGRATE-v2-to-v3> Migrate the stored entries from the stored protocol version to the current version. """
        # The Record does the heavy lifting, as it can load v2 and v3 entries and always stores as v3.
        # Therefore we only need to write out.
        records: List[Record] = self.get_entries()
        self._write_out(records)

    def get_entries(self) -> List[Record]:
        """ Access the entries on this day. """

        if not os.path.lexists(self.get_path()):
            return []

        entries: List[Record] = []

        # "If csvfile is a file object, it should be opened with newline=''."
        # See: https://docs.python.org/3/library/csv.html
        with open(self.get_path(), "r", newline="") as protocol_file:
            reader = csv.reader(protocol_file)
            for row in reader:
                record = Record.from_protocol_row(row)
                entries.append(record)

        if 0 == len(entries):
            raise IOError(f"Empty protocol file on disk: {self.get_path()}")

        return entries

    def add(self, record: Record) -> None:
        """ Store a new entry on disk. Rewrites the file. """

        if record.start.date() != self._date() or record.end.date() != self._date():
            raise IOError("Given start or end time lie on a different day!")

        entries: List[Record] = self.get_entries()
        entries.append(record)
        try:
            entries_processed: List[Record] = sort_and_merge(entries)
        except ValueError as ve:
            raise ValueError(f"{str(ve)}\nIn file: {self.get_path()}")

        self._write_out(records=entries_processed)

    def remove(self, record: Record) -> None:
        """ Remove a record from the protocol. Raises if it does not exist. """

        entries: List[Record] = self.get_entries()
        entries.remove(record)

        # If no entries remain, remove the empty file on disk.
        if 0 == len(entries):
            os.remove(self.get_path())
            return

        self._write_out(records=entries)

    def replace(self, record: Record, new_record: Record) -> None:
        """ Replace an entry in this object. """
        self.remove(record)
        self.add(new_record)

    def flush(self) -> None:
        """ Ensure that the cache is flushed to disk. """
        # Currently, no caching is implemented
        pass

    def _date(self) -> dt.date:
        return dt.date(year=self.year, month=self.month, day=self.day)

    def _write_out(self, records: List[Record]) -> None:
        """ Write the given records to the file. Overwrites contents. """

        # Ensure a protocol directory exists only when actually writing to it
        os.makedirs(os.path.dirname(self.get_path()), exist_ok=True)

        # "If csvfile is a file object, it should be opened with newline=''."
        # See: https://docs.python.org/3/library/csv.html
        with open(self.get_path(), "w", newline="") as protocol_file:
            protocol_writer = csv.writer(protocol_file, lineterminator=os.linesep)
            for record in records:
                row: List[str] = record.to_protocol_row()
                protocol_writer.writerow(row)


class ProtocolMonth(ProtocolMeta):
    """ Container for a protocol month. """

    def __init__(
        self, year: int, month: int, days_p: Dict[int, ProtocolDay], path: str
    ):
        """ Ctor. """
        util.verify_date_arguments(year=year, month=month)

        self.year = year
        self.month = month
        self.days_p = days_p
        self._path = path

    def migrate(self) -> None:
        """ <MIGRATE-v2-to-v3> Migrate the stored entries from the stored protocol version to the current version. """
        for dp in self.days_p.values():
            dp.migrate()

    def get_entries(self) -> List[Record]:
        """ Access the entries from this month. """

        entries: List[Record] = []
        for dp in self.days_p.values():
            entries.extend(dp.get_entries())

        return entries


class ProtocolYear(ProtocolMeta):
    """ Container for a protocol year. """

    def __init__(self, year: int, months_p: Dict[int, ProtocolMonth], path: str):
        """ Ctor. """
        util.verify_date_arguments(year=year)

        self.year = year
        self.months_p = months_p
        self._path = path

    def migrate(self) -> None:
        """ <MIGRATE-v2-to-v3> Migrate the stored entries from the stored protocol version to the current version. """
        for mp in self.months_p.values():
            mp.migrate()

    def get_entries(self) -> List[Record]:
        """ Access the entries from this year. """

        entries: List[Record] = []
        for mp in self.months_p.values():
            entries.extend(mp.get_entries())

        return entries


class Protocol(ProtocolMeta):
    """ Container for the protocol. """

    def __init__(self, years_p: Dict[int, ProtocolYear], path: str):
        """ Ctor. """
        self.years_p = years_p
        self._path = path

    def migrate(self) -> None:
        """ <MIGRATE-v2-to-v3> Migrate the stored entries from the stored protocol version to the current version. """
        for yp in self.years_p.values():
            yp.migrate()

    def get_entries(self) -> List[Record]:
        """ Access the entries in the protocol. """

        entries: List[Record] = []
        for yp in self.years_p.values():
            entries.extend(yp.get_entries())

        return entries


def sort_and_merge(entries: List[Record]) -> List[Record]:
    """ Sort the given entries based on their start time and merge touching and mergeable entries. """

    # Before entries are added, the DAO checks and prevents overlaps. Therefore, we can
    # assume that entries should be either apart or "touch" and raise otherwise.

    if not entries:
        return []

    # Intentionally create a copy
    entries = sorted(entries, key=lambda entry: entry.start)
    result: List[Record] = []

    # Merging requires a base entry
    result.append(entries[0])
    last_insert: int = 0
    # Iterate the rest
    for i in range(1, len(entries)):
        next_record: Record = entries[i]
        last_record: Record = result[last_insert]

        if next_record.end <= last_record.start:
            raise RuntimeError("Invalid sorting")

        # Error case (overlapping entries): Should only occur after manual edits
        if next_record.start < last_record.end:
            raise ValueError(
                "Overlapping entries detected – please fix manually. "
                f"Offending records:\n  {last_record}\n  {next_record}"
            )

        try:
            merged_record: Record = last_record.merge(next_record)
            # Mergeable: Merge and store
            print(
                "Info: Detected mergeable entries in protocol. Merging...\n"
                f"  {last_record.strf(TIME_FORMAT)}"
                f"    +"
                f"  {next_record.strf(TIME_FORMAT)}"
                f"    ="
                f"  {merged_record.strf(TIME_FORMAT)}"
            )
            result[last_insert] = merged_record
        except Record.UnmergeableError:
            # Not mergeable: Store
            result.append(next_record)
            last_insert += 1
            continue

    return result
