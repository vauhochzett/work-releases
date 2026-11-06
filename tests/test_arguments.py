"""Unit tests for arguments.py"""

import itertools
import random
import string
from collections.abc import Generator
from unittest.mock import patch

from work.components.arguments import MODES, Arguments, Mode


def generate_aliases() -> Generator[str, None, None]:
    """Generate arbitrary aliases of length 7–20"""
    while True:
        length = random.randint(7, 20)
        letters = random.sample(string.ascii_letters, k=length)
        yield "".join(letters)


def test_inject_aliases():
    """Tests for Arguments.inject_aliases()."""
    mode_count: int = random.randint(3, 5)
    aliases_dict: dict[str, list[str]] = {}
    # must use list for sampling
    for mode_key in random.sample(list(MODES), k=mode_count):
        alias_count: int = random.randint(0, 5)
        aliases_dict[mode_key] = list(itertools.islice(generate_aliases(), alias_count))
    Arguments.inject_aliases(aliases_dict)
    for modified_mode_key, aliases in aliases_dict.items():
        mode: Mode = MODES[modified_mode_key]
        assert mode.names == [modified_mode_key, *aliases]


def single_macro_substitution(argv: list[str], macros_mapping: dict[str, str]) -> None:
    """Try substituting a single macro in the given argv."""
    with patch("sys.argv", argv):
        Arguments.substitute_macros(macros_mapping)


def assemble_argv(argv: list[str]) -> list[str]:
    """Return a copy of the given list, prepended with the program name."""
    return ["work.py"] + argv


def test_substitute_macros():
    """Tests for Arguments.substitute_macros() – basic cases."""
    macros_mapping: dict[str, str] = {
        "ls": "list",
        "day": "list --include-active --with-breaks",
        "vby": "view balance -1",
        "addy": "add 10 12:00 --force",
        "standup": 'add  -m "Daily standup"',
    }

    # no match
    no_match_argvs: list[list[str]] = [
        assemble_argv(other_argv)
        for other_argv in [
            [],
            ["-V"],
            ["-d", "status"],
            ["--help-verbose"],
            ["list", "--include-active"],
        ]
    ]
    for invalid_pos_argv in no_match_argvs:
        before_argv = invalid_pos_argv.copy()
        single_macro_substitution(invalid_pos_argv, macros_mapping)
        assert before_argv == invalid_pos_argv

    # match
    match_argvs_before_after: list[tuple[list[str], list[str]]] = [
        (assemble_argv(other_argv), assemble_argv(expected_argv))
        for other_argv, expected_argv in [
            (["ls"], ["list"]),  # base case
            (["ls", "oh", "my"], ["list", "oh", "my"]),  # arguments after
            (["ls", "--oh", "--my"], ["list", "--oh", "--my"]),  # flags after
            (["--debug", "-v", "ls"], ["--debug", "-v", "list"]),  # flags before
            (["day"], ["list", "--include-active", "--with-breaks"]),  # complex case 1
            (["addy"], ["add", "10", "12:00", "--force"]),  # complex case 2
            (["standup"], ["add", "-m", "Daily standup"]),  # quotes, extra spaces
            (  # complex case + arguments + flags (before and after)
                ["-d", "--yes", "addy", "oh", "--Fc", "type"],
                ["-d", "--yes", "add", "10", "12:00", "--force", "oh", "--Fc", "type"],
            ),
            # argument name overlaps a mode name -> valid
            (["ls", "--config", "stop"], ["list", "--config", "stop"]),
        ]
    ]
    for in_argv, expected_argv in match_argvs_before_after:
        single_macro_substitution(in_argv, macros_mapping)
        assert in_argv == expected_argv

    # invalid macros are detected by RC._verify_macros()


def test_substitute_macros_no_subsitution():
    """Tests for Arguments.substitute_macros() – detection but no substitution.

    Examples that contain a valid macro that should not be substituted."""
    macros_mapping: dict[str, str] = {"vby": ""}
    Arguments.inject_aliases({"add": ["a"]})

    no_substitution_argvs: list[list[str]] = [
        assemble_argv(other_argv)
        for other_argv in [
            ["list", "vby"],
            ["--debug", "add", "vby"],
            ["a", "-m", "vby"],  # also detect aliases
            ["list", "--include-active", "vby"],
            ["--debug", "view", "--without", "vby", "--with"],
        ]
    ]
    # should not modify the argv
    for no_substitution_argv in no_substitution_argvs:
        expected_argv = no_substitution_argv.copy()
        single_macro_substitution(no_substitution_argv, macros_mapping)
        assert no_substitution_argv == expected_argv
