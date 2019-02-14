#!/usr/bin/env python3
# encoding=utf-8

""" Shared constants """


PROTOCOL_VERSION = 2

# Paths
PROTOCOL_FILE_EXTENSION = "wprot"
INFO_FILE_NAME = "info.winf"
RUN_FILE_NAME = "running.wtime"

# Formats
TIME_FORMAT = "%Y-%m-%d %H:%M"

# Patterns
INFO_FILE_PATTERN = r"work-time-protocol/protocol-v(\d{1,2})/last-edit:(\d{4}-\d{2}-\d{2}\s\d{2}:\d{2})/hash:([^\n]+)\n"
TIME_PATTERN = r"\d{4}-\d{2}-\d{2}\s\d{2}:\d{2}"
YEAR_DIR_PATTERN = r"\d{4}"
MONTH_DIR_PATTERN = r"([1-9]|1[0-2])"
DAY_PATTERN = r"([1-2]?[1-9]|3[0-1])"
DAY_FILE_PATTERN = DAY_PATTERN + r"\." + PROTOCOL_FILE_EXTENSION
