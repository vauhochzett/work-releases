#!/usr/bin/env python3
""" Check if the versions are consistent (long-term idea: update files). """

import importlib
import os.path
import re
import sys
from typing import List


# Two places to check:
TOML:str = "pyproject.toml"
MAIN_FILE:List[str] = ["src", "work"]


def main():
    toml_version:str
    main_file_version:str

    work = importlib.import_module(".".join(MAIN_FILE))
    main_file_version = work.__version__

    if not os.path.lexists(TOML):
        toml_version = main_file_version
    else:
        with open(TOML, "r") as toml_file:
            for line in toml_file.readlines():
                m = re.fullmatch(r"version\s*=\s*\"(\d+(\.\d+)+)\"\s*\n", line)
                if not m:
                    continue
                toml_version = m.groups()[0]

    if main_file_version != toml_version:
        print(
            "Error: Inconsistent versions.\n"
            f"{os.path.join(*MAIN_FILE) + '.py':<20} = {main_file_version}\n"
            f"{TOML:<20} = {toml_version}")
        sys.exit(1)

    print(f"Versions consistent (@ {main_file_version})")
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Exit code for Ctrl-C
        sys.exit(130)
