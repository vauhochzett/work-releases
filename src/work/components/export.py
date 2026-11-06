"""Export functionality."""

import csv
import datetime as dt
import os
import sys
from dataclasses import dataclass
from functools import partial
from typing import Literal

from work.components import consts, dt_format
from work.components.container import Record, sort_and_merge
from work.components.dao.recess import RecessDao, Vacation

MergeStrategy = None | Literal["squash", "reduce"]


class Exporter:
    """Configure and manage record exports."""

    def __init__(self, target, selection: dict[dt.date, list[Record]]):
        assert consts.RECORDS_VERSION == 3
        self.target = target
        self.selection = selection

    def csv(self) -> None:
        """Export in "csv" format."""
        writer = csv.writer(self.target, lineterminator=os.linesep)

        writer.writerow(["start", "end", "category", "message"])

        for records in self.selection.values():
            record: Record
            for record in records:
                writer.writerow(record.to_protocol_row())

    def tng(
        self,
        recess_dao: RecessDao,
        merge: MergeStrategy,
        expected_hours: dict[str, float],
        vacation_category: str,
    ) -> None:
        """
        Export in "tng" format.

        :param expected_hours: The hours expected on each day of the week.
        :param vacation_category: The category used for exported vacation entries.
        """

        warnings: list[str] = []

        date: dt.date
        records: list[Record]
        printed_one: bool = False
        for date, records in self.selection.items():
            regular = dt.timedelta(
                hours=expected_hours[consts.WEEKDAYS[date.weekday()]]
            )
            # Vacations are exported, as they need to be booked.
            vacations: list[Vacation] = [
                rec
                for rec in recess_dao.get_recesses_for(date)
                if isinstance(rec, Vacation)
            ]
            assert len(vacations) in [0, 1]
            if vacations:
                vacation: Vacation = vacations[0]
                vac_rec_start = dt.datetime.combine(date, dt.time(8, 0))
                vac_rec_end = vac_rec_start + vacation.length(regular)
                vacation_record = Record(vac_rec_start, vac_rec_end, vacation_category)
                vacation_added: bool = self._tng_add_vacation(records, vacation_record)

                # Fallback: Export separately and let user resolve manually
                if not vacation_added:
                    warnings.append(
                        f"{date} is recorded as a vacation day, but has logged "
                        "entries as well. Automatic overlap resolution failed.\n"
                        "Your logged entries were exported with a separate day "
                        "header and need to be joined manually."
                    )

                    self._tng_export_day(
                        date,
                        [vacation_record],
                        prepend_empty_line=printed_one,
                        merge=merge,
                    )
                    printed_one = True

            if records:
                self._tng_export_day(
                    date, records, prepend_empty_line=printed_one, merge=merge
                )
                printed_one = True

        for warning in warnings:
            print(f"\nWarning: {warning}", file=sys.stderr)

    @staticmethod
    def _tng_add_vacation(records: list[Record], vacation_record: Record) -> bool:
        """
        Try to add a vacation record to the (sorted) records of a day in-place
        without overlapping any. Return `True` if that was successful.
        """

        # No records at all, or no records that would overlap.
        if not records or records[0].start >= vacation_record.end:
            records.insert(0, vacation_record)
            return True

        latest_end = dt.datetime.combine(vacation_record.end, dt.time(20, 0))
        assert latest_end > vacation_record.end
        shift: dt.timedelta = latest_end - vacation_record.end

        # Try fitting the vacation record at the end of the day.
        evening_vacation = vacation_record.shifted(by=shift)
        if records[-1].end <= evening_vacation.start:
            records.append(evening_vacation)
            return True

        return False

    def _tng_export_day(
        self,
        date: dt.date,
        records: list[Record],
        prepend_empty_line: bool,
        merge: MergeStrategy,
    ):
        my_print = partial(print, file=self.target)
        weekdays = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
        if prepend_empty_line:
            my_print()  # empty line between days

        # Day header
        my_print(f"* {weekdays[date.weekday()]}. {date.strftime('%d.%m.')}")

        # Entries
        if merge is not None:
            merged_messages = TngPreprocessor.merge_entries(records, merge)
            records = sort_and_merge(merged_messages, output=False)
        record: Record
        for record in records:
            message = TngPreprocessor.process_message(record.message)

            my_print(
                "{} - {} {} {}".format(
                    record.start.strftime("%H:%M"),
                    # An end time of midnight must be formatted as "24:00".
                    dt_format.strftime_relative(record.end, "%H:%M", date),
                    record.category,
                    message,
                )
            )


@dataclass
class PreMergedRecord:
    """Container for a record group being merged."""

    start: dt.datetime
    end: dt.datetime
    category: str
    messages: list[str]

    @property
    def message(self):
        """Join the set of messages into one."""
        return TngPreprocessor.MESSAGE_SEPARATOR.join(self.messages)

    def create(self) -> Record:
        """Combine into a joined Record."""
        return Record(
            self.start,
            self.end,
            category=self.category,
            message=self.message,
        )

    # Only add non-empty and new messages
    def add(self, addition: Record):
        """Add a new record to the group."""
        assert addition.start == self.end
        assert addition.category == self.category
        self.end = addition.end
        if addition.message and addition.message not in self.messages:
            self.messages.append(addition.message)


class TngPreprocessor:
    """Prepare entries for TNG export."""

    # Separator when merging messages
    MESSAGE_SEPARATOR: str = "; "

    # Maximum length for a message in the export
    MAXIMUM_MESSAGE_LENGTH: int = 500

    @classmethod
    def merge_entries(
        cls, entries: list[Record], strategy: MergeStrategy
    ) -> list[Record]:
        """Merge (combine) touching entries with the same category.
        Entries must already be sorted.

        :param merge: The strategy to follow.
            "squash" merges all touching entries.
            "reduce" only merges entries with empty or duplicate messages.
        """

        if not entries or strategy is None:
            return entries

        def start_group(first: Record) -> PreMergedRecord:
            messages: list[str] = [first.message] if first.message else []
            return PreMergedRecord(first.start, first.end, first.category, messages)

        def are_mergeable(base: PreMergedRecord, new: Record) -> bool:
            if base.end != new.start or base.category != new.category:
                return False

            def reducable(given: Record | PreMergedRecord) -> bool:
                return not given.message

            match strategy:
                # Squashing means that all entries of the same category are merged.
                case "squash":
                    return True
                # Reject if both are not considered mergeable.
                case "reduce":
                    return (
                        reducable(new)
                        or new.message in base.messages
                        or reducable(base)  # Only compute if necessary
                    )

        merged_entries: list[Record] = []
        pre_merged: PreMergedRecord = start_group(entries[0])
        for next_record in entries[1:]:
            if are_mergeable(pre_merged, next_record):
                pre_merged.add(next_record)
            else:
                merged_entries.append(pre_merged.create())
                pre_merged = start_group(next_record)
        # Add last group (still open)
        merged_entries.append(pre_merged.create())

        return merged_entries

    @classmethod
    def process_message(cls, message: str) -> str:
        """Truncate to maximum length and remove non-ASCII characters."""

        truncated: str = message
        if len(message) > cls.MAXIMUM_MESSAGE_LENGTH:
            truncated = message[: cls.MAXIMUM_MESSAGE_LENGTH - 3] + "..."

        return "".join(cls._process_char(char) for char in truncated)

    @staticmethod
    def _process_char(char: str) -> str:
        """Keep ASCII characters and umlauts, replace any other character."""
        if ord(char) < 127 or char in "äöüÄÖÜß":
            return char
        elif char == "–":  # en dash
            return "-"
        else:
            return "_"
