#!/usr/bin/env python3
""" Unit tests for work.py """

import datetime as dt

import work

LONG_TIME_FORMAT = "%H:%M %d.%m.%Y"
TIME_FORMATTER = lambda t: t.strftime("%H:%M (%d.%m.%Y)")

def main():
    test_parse_time_at()
    test_get_time_offset()
    test_get_time_rounded()


def test_parse_time_at():
    """ Tests for work.parse_time_at(time_at_str) """

    # given_str, expected_result
    test_cases = [
        # Just the hour
        ( "0", get_time_HHMM_today("00:00")),
        ( "1", get_time_HHMM_today("01:00")),
        ("12", get_time_HHMM_today("12:00")),
        ("19", get_time_HHMM_today("19:00")),
        ("23", get_time_HHMM_today("23:00")),

        # HH:MM
        ("00:00", get_time_HHMM_today("00:00")),
        ("05:2" , get_time_HHMM_today("05:02")),
        ( "7:29", get_time_HHMM_today("07:29")),
        ("22:01", get_time_HHMM_today("22:01")),
        ("23:59", get_time_HHMM_today("23:59")),
    ]

    for given_str, expected_result in test_cases:
        actual_result = work.parse_at_parameter(given_str)
        if not times_are_equal(expected_result, actual_result):
            print_error("test_parse_time_at", expected_result, actual_result, TIME_FORMATTER)
            return

    print_success("test_parse_time_at")


def test_get_time_offset():
    """ Tests for work.get_time_offset(baseline_time, offset) """

    time_nooffset_1 = get_time_HHMM("12:20")
    time_nooffset_2 = get_time_HHMM("23:10")
    time_nooffset_3 = get_time_HHMM("00:00")

    # offset, mode, baseline_time, expected_result
    test_cases = [
        # No offset
        (0, work.START, time_nooffset_1, time_nooffset_1),
        (0, work.START, time_nooffset_2, time_nooffset_2),
        (0, work.STOP, time_nooffset_3, time_nooffset_3),

        # Normal cases (within the same hour)
        (  1, work.START, get_time_HHMM("19:58"), get_time_HHMM("19:56")),
        ( -5, work.STOP, get_time_HHMM("05:05"), get_time_HHMM("05:00")),
        ( 20, work.START, get_time_HHMM("12:02"), get_time_HHMM("12:20")),
        (-33, work.START, get_time_HHMM("09:52"), get_time_HHMM("09:17")),
        ( 54, work.STOP, get_time_HHMM("23:01"), get_time_HHMM("23:59")),

        # Edge cases 1: Over hour boundaries
        (  3, work.STOP, get_time_HHMM("19:58"), get_time_HHMM("20:03")),
        ( -6, work.STOP, get_time_HHMM("20:01"), get_time_HHMM("19:59")),
        ( 29, work.START, get_time_HHMM("00:50"), get_time_HHMM("01:19")),
        (-59, work.START, get_time_HHMM("22:50"), get_time_HHMM("21:51")),
        (600, work.START, get_time_HHMM("01:03"), get_time_HHMM("11:00")),

        # Edge cases 2: Over day boundaries
        (  5, work.START, dt.datetime.strptime("23:59 01.01.2000", LONG_TIME_FORMAT), dt.datetime.strptime("00:00 02.01.2000", LONG_TIME_FORMAT)),
        (-10, work.STOP, dt.datetime.strptime("00:03 12.02.2012", LONG_TIME_FORMAT), dt.datetime.strptime("23:55 11.02.2012", LONG_TIME_FORMAT)),
        (200, work.START, dt.datetime.strptime("23:00 12.05.2018", LONG_TIME_FORMAT), dt.datetime.strptime("02:20 13.05.2018", LONG_TIME_FORMAT)),

        # Edge cases 3: Over year boundaries
        ( -1, work.START, dt.datetime.strptime("00:00 01.01.2000", LONG_TIME_FORMAT), dt.datetime.strptime("23:59 31.12.1999", LONG_TIME_FORMAT)),
        (361, work.STOP, dt.datetime.strptime("17:58 31.12.2019", LONG_TIME_FORMAT), dt.datetime.strptime("00:01 01.01.2020", LONG_TIME_FORMAT)),
    ]

    for offset, mode, baseline_time, expected_result in test_cases:
        actual_result = work.get_time_offset(baseline_time, offset, mode)
        if not times_are_equal(expected_result, actual_result):
            print_error("test_get_time_offset", expected_result, actual_result, TIME_FORMATTER)
            return

    print_success("test_get_time_offset")


def test_get_time_rounded():
    """ Tests for work.get_time_rounded(baseline_time, mode) """

    time_norounding_1 = get_time_HHMM("9:15")
    time_norounding_2 = get_time_HHMM("15:00")
    time_norounding_3 = get_time_HHMM("23:30")

    # mode, baseline_time, expected_result
    test_cases = [
        # No rounding necessary
        (work.START, time_norounding_1, time_norounding_1),
        (work.STOP,  time_norounding_1, time_norounding_1),
        (work.START, time_norounding_2, time_norounding_2),
        (work.STOP,  time_norounding_3, time_norounding_3),

        # Rounding down (normal)
        (work.START, get_time_HHMM("09:14"), get_time_HHMM("09:00")),
        (work.START, get_time_HHMM("20:40"), get_time_HHMM("20:30")),
        (work.START, get_time_HHMM("12:25"), get_time_HHMM("12:15")),

        # Rounding down (edge: hour boundary)
        (work.START, get_time_HHMM("08:01"), get_time_HHMM("08:00")),
        (work.START, get_time_HHMM("21:59"), get_time_HHMM("21:45")),

        # Rounding up (normal)
        (work.STOP, get_time_HHMM("13:20"), get_time_HHMM("13:30")),
        (work.STOP, get_time_HHMM("19:33"), get_time_HHMM("19:45")),
        (work.STOP, get_time_HHMM("23:12"), get_time_HHMM("23:15")),

        # Rounding up (edge: hour boundary)
        (work.STOP, get_time_HHMM("05:01"), get_time_HHMM("05:15")),
        (work.STOP, get_time_HHMM("02:59"), get_time_HHMM("03:00")),
        (work.STOP, get_time_HHMM("18:57"), get_time_HHMM("19:00")),

        # Sanity check days and years being handled (normal case, edge case)
        (work.START, dt.datetime.strptime("00:01 12.02.1999", LONG_TIME_FORMAT), dt.datetime.strptime("00:00 12.02.1999", LONG_TIME_FORMAT)),
        (work.START, dt.datetime.strptime("23:59 01.01.2000", LONG_TIME_FORMAT), dt.datetime.strptime("23:45 01.01.2000", LONG_TIME_FORMAT)),
        (work.STOP, dt.datetime.strptime("00:14 01.01.2001", LONG_TIME_FORMAT), dt.datetime.strptime("00:15 01.01.2001", LONG_TIME_FORMAT)),
        (work.STOP, dt.datetime.strptime("23:55 31.12.2018", LONG_TIME_FORMAT), dt.datetime.strptime("00:00 01.01.2019", LONG_TIME_FORMAT)),
        (work.STOP, dt.datetime.strptime("23:52 01.01.2000", LONG_TIME_FORMAT), dt.datetime.strptime("00:00 02.01.2000", LONG_TIME_FORMAT))
    ]

    for mode, baseline_time, expected_result in test_cases:
        actual_result = work.get_time_rounded(baseline_time, mode)
        if not times_are_equal(expected_result, actual_result):
            print_error("test_get_time_rounded-default", expected_result, actual_result, TIME_FORMATTER)
            return

    # A few test cases with different buckets
    test_cases_buckets = [
        (work.START, get_time_HHMM("02:59"),  5, get_time_HHMM("02:55")),
        (work.START, get_time_HHMM("02:59"), 15, get_time_HHMM("02:45")),
        (work.START, get_time_HHMM("02:59"), 30, get_time_HHMM("02:30")),
        (work.START, get_time_HHMM("02:59"), 60, get_time_HHMM("02:00")),
        (work.STOP, get_time_HHMM("20:03"), 1, get_time_HHMM("20:03")),
        (work.STOP, get_time_HHMM("20:03"), 20, get_time_HHMM("20:20")),
        (work.STOP, get_time_HHMM("20:03"), 40, get_time_HHMM("20:40")),
    ]

    for mode, baseline_time, buckets, expected_result in test_cases_buckets:
        actual_result = work.get_time_rounded(baseline_time, mode, buckets=buckets)
        if not times_are_equal(expected_result, actual_result):
            print_error("test_get_time_rounded-buckets", expected_result, actual_result, TIME_FORMATTER)
            return

    print_success("test_get_time_rounded")


def get_time_HHMM(time_string):
    return dt.datetime.strptime(time_string, "%H:%M")


def get_time_HHMM_today(time_string):
    dt_other = get_time_HHMM(time_string)
    return dt.datetime.now().replace(hour=dt_other.hour, minute=dt_other.minute)


def times_are_equal(baseline_dt, result_dt):
    return 30 > abs((baseline_dt - result_dt).total_seconds())


def print_error(method_name, expected, actual, result_formatter):
    print("ERROR ({}): Expected: {}, Actual: {}"
        .format(method_name, result_formatter(expected), result_formatter(actual)))


def print_success(method_name):
    print("GOOD ({})".format(method_name))


if __name__ == "__main__":
    main()
