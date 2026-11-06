"""The DAO for the flags file."""

import json
import pathlib


class Flags:
    """Read and modify flags."""

    def __init__(self, flag_file: pathlib.Path, no_set_flags: bool = False) -> None:
        self._file: pathlib.Path = flag_file
        self._no_set_flags = no_set_flags
        self._flags: list[str] = []
        self._load()

    def _load(self) -> None:
        """Load flags into memory."""

        if not self._file.exists():
            return

        flags_text: str = self._file.read_text(encoding="utf-8")
        try:
            self._flags = json.loads(flags_text)
        except json.JSONDecodeError:
            self._file.unlink()
            return

    def is_set(self, key: str) -> bool:
        """Return if given flag is set."""
        return key in self._flags

    def set(self, *flags: str) -> None:
        """Add given flag(s) to flag store."""
        if self._no_set_flags:
            return
        self._flags.extend(flags)
        self._write()

    def _write(self) -> None:
        """Write flags to disk."""
        # Ensure that the state directory exists before writing
        self._file.parent.mkdir(parents=True, exist_ok=True)

        flags_text: str = json.dumps(self._flags, indent="\t", ensure_ascii=False)
        self._file.write_text(flags_text, encoding="utf-8", newline="\n")
