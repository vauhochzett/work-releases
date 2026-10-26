"""CLI tests for full E2E scenarios.

The app is run in a subprocess with all paths pointing to a temporary directory.
"""

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_work(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run work with all file paths set below `home`."""

    env: dict[str, str] = {
        **os.environ,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_STATE_HOME": str(home / "state"),
        "XDG_DATA_HOME": str(home / "data"),
    }
    return subprocess.run(
        [sys.executable, "-c", "from work import cli; cli()", *args],
        env=env,
        stdin=subprocess.DEVNULL,  # Fail if there is an interactive prompt
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["status"], id="status"),
        pytest.param(["list"], id="list"),
        pytest.param(["free-days", "--list"], id="free-days"),
        pytest.param(["export", "tng"], id="export"),
        pytest.param(["config", "--path"], id="config"),  # Maintenance mode
    ],
)
def test_fresh_start(tmp_path: Path, args: list[str]):
    """Tests for a fresh start of a new installation."""

    first_start_messages: list[str] = [
        "Configuration file with default values created",
        "Initialized the directory",
        "Welcome to work version",
    ]

    first = run_work(tmp_path, *args)
    assert first.returncode == 0, first.stderr
    # Notices about the setup are diagnostic and expected on stderr
    for message in first_start_messages:
        assert message in first.stderr
        assert message not in first.stdout

    # No migration on a fresh start
    assert "migrat" not in first.stdout.casefold()

    assert (tmp_path / "config" / "workrc").is_file()
    assert (tmp_path / ".local" / "share" / "work" / "records").is_dir()
    assert (tmp_path / "state" / "work" / "flags.wstate").is_file()

    second = run_work(tmp_path, *args)
    assert second.returncode == 0, second.stderr
    for message in first_start_messages:
        assert message not in second.stdout + second.stderr


def snapshot(directory: Path) -> dict[str, bytes]:
    """Return the content of all files below `directory`."""
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize(
    ("args", "expected_output"),
    [
        pytest.param(["switch", "00:20", "--start", "00:30"], "restarted", id="switch"),
        pytest.param(["resume", "--force"], "Resuming", id="resume"),
        pytest.param(["remove", "--all"], "Removed 1 record", id="remove"),
        pytest.param(
            ["free-days", "--add-holiday", "25.12.2030"], "Added", id="holiday"
        ),
    ],
)
def test_dry_run(tmp_path: Path, args: list[str], expected_output: str):
    """A dry run must behave like a normal run, but not change any files."""

    # We can't (easily) fake the current time in a subprocess run, so instead we
    # use fixed times (see parameterize above) and only run when they are valid.
    earliest_run: dt.time = dt.time(0, 20)
    if dt.datetime.now().time() < earliest_run:
        pytest.fail(
            f"This test can only run between {earliest_run:%H:%M} and midnight."
        )

    for setup in [
        ["add", "00:01", "00:05"],
        ["start", "00:10"],
        ["free-days", "--add-holiday", "24.12.2030"],
    ]:
        result = run_work(tmp_path, *setup)
        assert result.returncode == 0, result.stderr

    before: dict[str, bytes] = snapshot(tmp_path)
    result = run_work(tmp_path, "--dry-run", *args)
    assert result.returncode == 0, result.stderr
    assert expected_output in result.stdout
    assert before == snapshot(tmp_path)


def test_dry_run_checks(tmp_path: Path):
    """A dry run must fail for operations that would fail in a normal run."""

    result = run_work(tmp_path, "free-days", "--add-holiday", "24.12.2030")
    assert result.returncode == 0, result.stderr

    dry_result = run_work(tmp_path, "-y", "free-days", "--add-holiday", "24.12.2030")
    assert dry_result.returncode != 0
    assert "Added" not in dry_result.stdout
    assert "already stored" in dry_result.stdout + dry_result.stderr
