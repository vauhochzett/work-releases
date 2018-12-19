#!/usr/bin/env python3
# encoding=utf-8

""" The work time protocol app tracks working hours in an interaction model similar to git. """

import sys
assert sys.version_info >= (3, 6)

import argparse
import csv
import datetime as dt
import hashlib
import os
import re
import time


# Versions
VERSION = 0.2
PROTOCOL_VERSION = 1

# Paths
PROTOCOL_DIRECTORY = os.path.expanduser("~/.work")
PROTOCOL_FILE_PATH = os.path.join(PROTOCOL_DIRECTORY, "protocol.wprot")
INFO_FILE_PATH = os.path.join(PROTOCOL_DIRECTORY, "info.winf")
RUN_FILE_PATH = os.path.join(PROTOCOL_DIRECTORY, "running.wrun")

# Formats
TIME_FORMAT = "%Y-%m-%d %H:%M"
TIME_FORMAT_READABLE = "%H:%M (on %d.%m.%Y)"

# Patterns
INFO_FILE_PATTERN = r"work-time-protocol/protocol-v(\d{1,2})/last-edit:(\d{4}-\d{2}-\d{2}\s\d{2}:\d{2})/hash:([^\n]+)\n"
TIME_PATTERN = r"\d{4}-\d{2}-\d{2}\s\d{2}:\d{2}\n"

# Commands
START = "start"
STOP = "stop"
STATUS = "status"
CANCEL = "cancel"


def main():
    parser = argparse.ArgumentParser(prog="work")
    parser.add_argument("--version", "-v", action="version", version="%(prog)s " + str(VERSION))

    # TODO Edit mode?
    parser.add_argument("mode", help="What to do",
        choices=[START, STOP, CANCEL, STATUS])

    # Start / Stop flags
    # work start
    # work stop --at 12:20 / -a 9
    # work start --from -10 / -f 10
    time_group = parser.add_mutually_exclusive_group()
    time_group.add_argument("--at", "-a", metavar="TIME",
        help="Start at the specified time (exact)")
    time_group.add_argument("--from", "-f", dest="from_", metavar="OFFSET", type=int,
        help="Start at the current time minus (or plus) the given offset")

    args = parser.parse_args()

    # Make sure we have a working directory to use.
    check_dir_or_create()
    # Verify the protocol integrity
    ensure_protocol_integrity_safe()

    # start / stop mode: Parse the requested time
    selected_time = None
    if args.mode in [START, STOP]:
        selected_time = get_time(args)

    if args.mode == START:
        start(selected_time)
    elif args.mode == STOP:
        stop(selected_time)
    elif args.mode == CANCEL:
        cancel()
    elif args.mode == STATUS:
        status()
    else:
        raise NotImplementedError("Mode " + args.mode + " is not implemented yet!")


### Modes ###


def start(start_time_dt):
    """
    Start the protocol with the given start time.
    Exits on termination.
    """

    if is_running_safe():
        print("Can't start protocol – a run is still active!")
        exit()

    create_run_file_safe(start_time_dt)

    print("Started work at {}".format(start_time_dt.strftime(TIME_FORMAT_READABLE)))
    exit()


def stop(end_time_dt):
    """
    Stop the protocol with the given end time.
    Exits on termination.
    """

    if not is_running_safe():
        print("Can't stop protocol – no run is currently active!")
        exit()

    # Parse the run file and delete it
    start_time_dt = parse_run_file_safe(purge=True)
    add_new_protocol_entry_safe(start_time_dt, end_time_dt)

    print("Stopped work at {}".format(end_time_dt.strftime(TIME_FORMAT_READABLE)))
    exit()


def cancel():
    """
    Cancels the current run.
    Exits on termination.
    """

    if is_running_safe():
        _purge_run_file()
        print("Run cancelled")
    else:
        print("No active run")

    exit()


def status():
    """
    Print the current status.
    Exits on termination.
    """

    if not is_running_safe():
        print("Inactive")
        return

    start_time_dt = parse_run_file_safe()
    print("Active since {}".format(start_time_dt.strftime(TIME_FORMAT_READABLE)))
    exit()


### Other functions ###


def check_dir_or_create():
    """
    Check if the working directory exists.
    If not: create.
    If the name is taken by a file: Print an error and exit.
    """

    if not os.path.lexists(PROTOCOL_DIRECTORY):
        os.mkdir(PROTOCOL_DIRECTORY)
        print("Initialized the directory {}".format(PROTOCOL_DIRECTORY))

    if not os.path.isdir(PROTOCOL_DIRECTORY):
        error("Protocol directory path is taken by a file; please delete it.")


def get_time(args):
    """
    Evaluate the args how a time is supposed to be calculated.
    Given with --at: Return it.
    Not given or based on offset: Calculate based on current time

    Modes:
    - --at XX   : complete time
    - --from XX : current time, offset by given value
    - (nothing) : current time, rounded

    Keyword arguments:
    - args          : command line args, containing all required info
    """

    baseline_dt = dt.datetime.now()

    if args.at:
        # Parse the given time
        return parse_time_at(args.at)
    elif args.from_:
        # Baseline offset by given number of minutes
        return get_time_offset(baseline_dt, args.mode, args.from_)

    # "else": Use baseline time and round
    return get_time_rounded(baseline_dt, args.mode)


def parse_time_at(time_at_str):
    """
    Return the time corresponding to the given string.
    Possible inputs:
    - 1:1 / 12:30 / 15:9 (%H:%M)
    - 2 / 19 / 23 (%H)

    Returns: a datetime object
    """

    if re.fullmatch(r"\d{1,2}", time_at_str):
        time_at_str += ":00"

    match = re.fullmatch(r"(\d{1,2}):(\d{1,2})", time_at_str)

    if not match:
        raise ValueError("String given to --at can only be of format \\d{1,2} or \\d{1,2}:\\d{1,2}")

    hour = int(match.group(1))
    minute = int(match.group(2))

    return dt.datetime.now().replace(hour=hour, minute=minute)


def get_time_offset(baseline_dt, offset, mode):
    """
    Return the given time offset by the given minutes.
    Rounds the input time to the nearest 5-minute bucket, based on the given mode.

    Returns: a datetime object
    """

    check_parameters_get_time(baseline_dt=baseline_dt, offset=offset, mode=mode)

    # Round to the nearest 5-minute bucket
    baseline_dt = get_time_rounded(baseline_dt, mode, buckets=5)

    delta = dt.timedelta(minutes=offset)
    return baseline_dt + delta


def get_time_rounded(baseline_dt, mode, buckets=15):
    """
    Round the given baseline time down (mode start) or up (mode stop).
    returns : the resulting struct_time

    Keyword arguments:
    - baseline_time : The baseline (datetime object)
    - mode          : start (down) or stop (up)
    - buckets       : time buckets to round to (default=15)

    Returns: a datetime object
    """

    check_parameters_get_time(baseline_dt=baseline_dt, mode=mode, buckets=buckets)

    modulo_min = baseline_dt.minute % buckets

    # Time is already rounded
    if modulo_min == 0:
        return baseline_dt

    offset = dt.timedelta(minutes=-modulo_min)

    # Start: Round down (done); Stop: Round up (+buckets)
    if mode == STOP:
        offset += dt.timedelta(minutes=buckets)

    return baseline_dt + offset


def check_parameters_get_time(baseline_dt=None, mode=None, offset=None, buckets=None):
    """ Checks all given parameters. """

    if baseline_dt is not None and not isinstance(baseline_dt, dt.datetime):
        raise TypeError("baseline_time needs to be given as a datetime; got: {} of type {}"
            .format(baseline_dt, type(baseline_dt)))

    if offset is not None and not isinstance(offset, (int, float)):
        raise TypeError("offset needs to be given as an int or float; got: {} of type {}"
            .format(offset, type(offset)))

    if mode is not None and mode not in [START, STOP]:
        raise ValueError("mode expected to be one of [" + START + ", " + STOP + "]; got: " + mode)

    if buckets is not None and (buckets < 1 or buckets > 60):
        raise ValueError("buckets expected to be in range [1, 60]; got: " + buckets)


### Utils ###


def _datetime_from_struct_time(struct_time):
    return dt.datetime.fromtimestamp(time.mktime(struct_time))


def error(err):
    """ Print error and exit. """
    _print_err(err)
    exit(1)


def _print_err(err):
    print("ERROR: {}".format(err))


def _run_safe(executable):
    """
    Run the given executable and catch any exceptions it raises.
    In case of such an exception, print the message and exit.
    """

    try:
        return executable()
    except Exception as err:
        error(err)


### File DAO ###

### Protocol and info I/O ###


def add_new_protocol_entry_safe(start_time_dt, end_time_dt, comment=""):
    """
    Add the given elements to the end of the protocol file.
    Checks validity of the info file and updates it after write.

    Side-effects: In case of an error, print the corresponding error message and exit.
    """
    _run_safe(lambda: _add_new_protocol_entry(start_time_dt, end_time_dt, comment))


def _add_new_protocol_entry(start_time_dt, end_time_dt, comment=""):
    """
    Add the given elements to the end of the protocol file.
    Raises if integrity of protocol or info file can't be verified.
    """

    _ensure_protocol_integrity()

    with open(PROTOCOL_FILE_PATH, "a") as protocol_file:
        fmt = lambda d: d.strftime(TIME_FORMAT)
        protocol_writer = csv.writer(protocol_file)
        protocol_writer.writerow([fmt(start_time_dt), fmt(end_time_dt), comment])

    # Update the edit time and hash
    _update_info_file()


def _update_info_file():
    """ Update the info file with the current time and a new protocol file hash. """

    content = "work-time-protocol/protocol-v{}/last-edit:{}/hash:{}\n".format(
        PROTOCOL_VERSION,
        dt.datetime.now().strftime(TIME_FORMAT),
        _hash_protocol_file()
    )

    with open(INFO_FILE_PATH, "w") as info_file:
        info_file.write(content)


def ensure_protocol_integrity_safe():
    """
    Check if a protocol exists and the corresponding info file matches it.

    Side-effects: In case of an error, print the corresponding error message and exit.
    """
    _run_safe(_ensure_protocol_integrity)


def _ensure_protocol_integrity():
    """
    Check if a protocol exists and the corresponding info file matches it.
    Raises if not.
    """

    protocol_file_exists = os.path.lexists(PROTOCOL_FILE_PATH)
    protocol_info_exists = os.path.lexists(INFO_FILE_PATH)

    # If the files both don't exist, they can be created safely.
    if not protocol_file_exists and not protocol_info_exists:
        return

    # If just one file exists, something has gone wrong.
    if protocol_file_exists ^ protocol_info_exists:
        raise IOError("A required file is missing! (Either the protocol or the protocol info file does not exist.)")

    info_file_content = None
    info_file_split = []
    info_file_match = None
    with open(INFO_FILE_PATH) as info_file:
        info_file_content = info_file.read()
        info_file_split = info_file_content.split("/")
        info_file_match = re.fullmatch(INFO_FILE_PATTERN, info_file_content)

    if (not len(info_file_split) == 4 or not info_file_match):
        raise IOError("Invalid info file at {}".format(INFO_FILE_PATH))

    # Version as expected?
    parsed_version = int(info_file_match.group(1))
    if parsed_version != PROTOCOL_VERSION:
        raise IOError("Unexpected protocol version {}, expected {}".format(parsed_version, PROTOCOL_VERSION))

    # Hash matches?
    parsed_hash = info_file_match.group(3)
    protocol_file_hash = _hash_protocol_file()
    if parsed_hash != protocol_file_hash:
        raise IOError("The info file contains a hash that does not correspond to the actual protocol file.")

    # Edit time corresponds to file modification time
    try:
        parsed_edit_time_dt = dt.datetime.strptime(info_file_match.group(2), TIME_FORMAT)
    except ValueError:
        raise IOError("Invalid time format \"{}\", expected \"{}\"".format(info_file_match.group(2), TIME_FORMAT))

    # We allow anything less than one minute difference, as we do not store the seconds
    protocol_mtime_dt = dt.datetime.fromtimestamp(os.path.getmtime(PROTOCOL_FILE_PATH))
    if 60 <= ((protocol_mtime_dt - parsed_edit_time_dt).total_seconds()):
        print("Warning! \"Last edit\" time does not correspond to system edit time of protocol file:\n"
            + "System responded: {}\n".format(protocol_mtime_dt.strftime(TIME_FORMAT))
            + "\"Last edit\" time: {}".format(parsed_edit_time_dt.strftime(TIME_FORMAT)))


def _hash_protocol_file():
    """ Return a has hex digest representing the protocol file. """

    with open(PROTOCOL_FILE_PATH, "r") as protocol_file:
        c = protocol_file.read()
        return hashlib.md5(c.encode("utf-8")).hexdigest()


### Run file I/O ###


def is_running_safe():
    """
    Try to check if a run file exists.

    Side-effects: In case of an invalid run file, print the corresponding error message and exit.
    """
    return _run_safe(_is_running)


def _is_running():
    """
    Check if a run file exists and if yes, whether it is valid.
    Raises if an invalid run file is found.
    """

    if not _run_file_exists():
        return False

    if not _run_file_is_valid():
        raise IOError("Invalid run file found!")

    return True


def parse_run_file_safe(purge=False):
    """
    Try to parse the run file.

    Side-effects: In case of an error, print the corresponding error message and exit.
    """
    return _run_safe(lambda: _parse_run_file(purge))


def _parse_run_file(purge):
    """
    Try to parse the run file.
    Raises if the file does not exist or is of invalid format.

    Keyword arguments:
    - purge : Delete the file after reading (to stop the run).
    """

    if not _run_file_exists():
        raise IOError("Could not read run file: It does not exist at {}!".format(RUN_FILE_PATH))

    if not _run_file_is_valid():
        raise IOError("Invalid run file! Please delete or fix. (Path: {})".format(RUN_FILE_PATH))

    contents = None
    with open(RUN_FILE_PATH, "r") as run_file:
        contents = run_file.readlines()

    if purge:
        _purge_run_file()

    return dt.datetime.strptime(contents[0][:-1], TIME_FORMAT)


def _purge_run_file():
    """ Trigger removal of the run file. """
    os.remove(RUN_FILE_PATH)


def create_run_file_safe(start_time_dt):
    """
    Try to create a run file with the given time.

    Side-effects: In case of an error, print the corresponding error message and exit.
    """
    _run_safe(lambda: _create_run_file(start_time_dt))


def _create_run_file(start_time_dt):
    """
    Create a run file with the given start time.
    Raises if file exists.
    """

    if _run_file_exists():
        raise IOError("Run file exists already! Could not create.")

    with open(RUN_FILE_PATH, "w") as run_file:
        run_file.write(start_time_dt.strftime(TIME_FORMAT) + "\n")


def _run_file_exists():
    """ Return if the run file exists. """
    return os.path.lexists(RUN_FILE_PATH)


def _run_file_is_valid():
    """
    Return if the run file is valid.
    Raises if file does not exist.
    """

    run_file_content = None
    with open(RUN_FILE_PATH, "r") as run_file:
        run_file_content = run_file.read()

    return re.fullmatch(TIME_PATTERN, run_file_content) is not None


### Main program trigger ###

if __name__ == "__main__":
    main()
