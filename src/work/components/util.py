"""Utils for the work module."""

import atexit
import datetime as dt
import re
import shutil
import tempfile
from fnmatch import fnmatchcase
from itertools import pairwise
from pathlib import Path


def contains_capital_letter(value: str) -> bool:
    """Check if the given string contains at least one capital letter."""
    return any(c.isupper() for c in value)


def fnmatch_smartcase(value: str, pattern: str) -> bool:
    """Proxy to `fnmatch` that supports smart case (from `fd`).

    If the given pattern contains at least one capital letter, the comparison is made
    case sensitively. Otherwise, it is case insensitive."""
    if not contains_capital_letter(pattern):
        value = value.casefold()
        pattern = pattern.casefold()
    return fnmatchcase(value, pattern)


def minutes_difference(start: dt.datetime, end: dt.datetime) -> float:
    """Calculates the minutes between start and end time. If end < start, the result is
    negative!"""
    return (end - start) / dt.timedelta(minutes=1)


def get_period(period_start: dt.date, period_end: dt.date) -> list[dt.date]:
    """
    Return a period defined by two dates.

    Raises if `period_start` > `period_end`.
    """
    if period_start > period_end:
        raise ValueError("Period start lies after period end.")

    days: int = (period_end - period_start).days + 1
    return [period_start + dt.timedelta(days=i) for i in range(days)]


def adjacent_dates(left: dt.date, right: dt.date) -> bool:
    """Check if the given dates are directly adjacent in ascending order."""
    return left + dt.timedelta(days=1) == right


def is_continuous_period(period: list[dt.date]) -> bool:
    """Check if the period given is uninterrupted. Does not sort input list!"""
    for left, right in pairwise(period):
        if not adjacent_dates(left, right):
            return False
    return True


def pluralize(number: float, item: str) -> str:
    """Return "<number> <item>" and append "s" if the given number is not 1."""
    postfix: str = "s" if number != 1 else ""
    return f"{number} {item}{postfix}"


def temporary_copy(directory: Path, prefix: str | None = None) -> Path:
    """Create a full temporary copy of `directory`, which is removed on exit."""
    temp_root = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(shutil.rmtree, temp_root, ignore_errors=True)
    copy: Path = temp_root / directory.name
    if directory.exists():
        # Copies the targets of symlinks (symlinks=False), not the links
        shutil.copytree(directory, copy)
    return copy


class Color:
    """See https://en.wikipedia.org/wiki/ANSI_escape_code#8-bit"""

    BLUE = 27
    GRAY = 242
    GREEN = 34
    ORANGE = 202
    RED = 9

    @staticmethod
    def color(text: str, clr_code: int, background: bool = False) -> str:
        """Color text with given color."""
        fg_bg_code = "38" if not background else "48"
        return Color._format(text=text, format_code=f"{fg_bg_code};5;{clr_code}")

    @staticmethod
    def bold(text: str) -> str:
        """Format text as bold."""
        return Color._format(text=text, format_code="1")

    @staticmethod
    def _format(text: str, format_code: str) -> str:
        return f"\x1b[{format_code}m{text}\x1b[0m"

    @staticmethod
    def clear(text: str) -> str:
        """Clear any applied escape sequences from the text."""
        return re.sub(r"\x1b\[[0-?]*[ -\/]*[@-~]", "", text)


class PrinTable:
    """Automatically justify strings in rows for a formatted table."""

    def __init__(self, padding: str = "") -> None:
        self.rows: list[list[str]] = []
        self.lines: dict[int, str] = {}
        self.padding: str = padding

    def add_row(self, row: list[str]) -> None:
        """Add a row, represented as a list of column entries."""
        self.rows.append(row)

    def add_line(self, char: str) -> None:
        """Add a line, e.g. below a heading. Fills a row with the given char(s)."""
        self.lines[len(self.rows)] = char

    def printable(self) -> list[list[str]]:
        """Return rows with each cell left-justified to match the column width."""
        padded_rows: list[list[str]] = [self._pad_row(row) for row in self.rows]

        # Calculate column widths for printing, ignoring color codes
        col_count: int = max((len(row) for row in padded_rows), default=0)
        col_widths: list[int] = [
            max(self._actual_len(row[i]) for row in padded_rows if i < len(row))
            for i in range(col_count)
        ]

        # Return justified rows
        formatted_rows: list[list[str]] = [
            [
                cell + " " * (col_widths[i] - self._actual_len(cell))
                for i, cell in enumerate(row)
            ]
            for row in padded_rows
        ]

        for offset, (insert_idx, char) in enumerate(self.lines.items()):
            line_row: list[str] = []
            for width in col_widths:
                line_row.append((width * char)[:width])
            formatted_rows.insert(insert_idx + offset, line_row)

        return formatted_rows

    def _pad_row(self, row: list[str]) -> list[str]:
        """Pad cells on the inside, i.e., not before the first or after the last."""
        if len(row) <= 1:
            return row
        return [
            f"{row[0]}{self.padding}",
            *[f"{self.padding}{cell}{self.padding}" for cell in row[1:-1]],
            f"{self.padding}{row[-1]}",
        ]

    def printable_str(self) -> list[str]:
        """
        Return rows justified (see `printable()`), but additionally combines the rows
        and trims excess space on the right.
        """
        return ["".join(row).rstrip() for row in self.printable()]

    @staticmethod
    def _actual_len(col: str) -> int:
        """The length of the string not counting escape sequences."""
        return len(Color.clear(col))
