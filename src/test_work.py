#!/usr/bin/env python3
""" Unit tests for work.py """

import datetime as dt
import math
import random

import work

LONG_TIME_FORMAT = "%H:%M %d.%m.%Y"
TIME_FORMATTER = lambda t: t.strftime("%H:%M (%d.%m.%Y)")

START = work.START_NAMES[0]
STOP = work.STOP_NAMES[0]


def test_get_time():
    """ Tests for the get_time argument unpacker. """

    # No time given in mode start – approximately now (but smaller)
    expected_result = dt.datetime.now()
    args_start = get_args_like_obj(None, None, START)
    args_stop = get_args_like_obj(None, None, STOP)
    actual_result_start = work.get_time(args_start)
    actual_result_stop = work.get_time(args_stop)

    # No more than 15 minutes difference to the actual time; start: positive (before); stop: negative (after)
    assert math.floor((expected_result - actual_result_start) / dt.timedelta(minutes=1)) in range(0, 15)
    assert math.floor((expected_result - actual_result_stop) / dt.timedelta(minutes=1)) in range(-15, 0)

    # given_at, given_on, expected_result
    test_cases = [
        # Only --at – all times today
        ("12",   None, get_datetime_HHMM("12:00")),
        ("19:3", None, get_datetime_HHMM("19:03")),
        ("1:54", None, get_datetime_HHMM("01:54")),

        # --at and --on (no year)
        ("09",    "12.2.",    get_datetime_HHMM_DDMM_YYYY("09:00", "12.02.")),
        ("15:20", "29.03.",   get_datetime_HHMM_DDMM_YYYY("15:20", "29.03.")),
        ("19:3",  "1.1.19",   get_datetime_HHMM_DDMM_YYYY("19:03", "01.01.", "2019")),
        ("2:22",  "23.12.21", get_datetime_HHMM_DDMM_YYYY("02:22", "23.12.", "2021")),
    ]

    for given_at, given_on, expected_result in test_cases:
        args = get_args_like_obj(at=given_at, on=given_on, mode=random.choice([START, STOP]))
        actual_result = work.get_time(args)
        assert datetimes_are_equal(expected_result, actual_result)


def get_args_like_obj(at, on, mode):

    class ns(object):
        def __init__(self, at, on, mode):
                self.at = at
                self.on = on
                self.mode = mode

    return ns(at=at, on=on, mode=mode)



def test_parse_date_str():
    """ Tests for work.parse_date_str(date_str) """

    # given_str, expected_result
    test_cases = [
        # No year given
        ("01.01.", get_date_DDMM("01.01.")),
        ("12.2.",  get_date_DDMM("12.02.")),
        ("29.03.", get_date_DDMM("29.03.")),
        ( "9.9.",  get_date_DDMM("09.09.")),
        ("24.12.", get_date_DDMM("24.12.")),

        # Explicit year given (%y)
        ("01.01.19", get_date_DDMMYYYY("01.01.2019")),
        (  "2.2.20", get_date_DDMMYYYY("02.02.2020")),
        ( "25.3.21", get_date_DDMMYYYY("25.03.2021")),
        (  "4.4.01", get_date_DDMMYYYY("04.04.2001")),
        ( "9.09.19", get_date_DDMMYYYY("09.09.2019")),
    ]

    for given_str, expected_result in test_cases:
        actual_result = work.parse_date_str(given_str)
        assert expected_result == actual_result


def test_parse_time_str():
    """ Tests for work.parse_time_str(time_str) """

    # given_str, expected_result
    test_cases = [
        # Just the hour
        ( "0", get_datetime_HHMM("00:00")),
        ( "1", get_datetime_HHMM("01:00")),
        ("12", get_datetime_HHMM("12:00")),
        ("19", get_datetime_HHMM("19:00")),
        ("23", get_datetime_HHMM("23:00")),

        # HH:MM
        ("00:00", get_datetime_HHMM("00:00")),
        ("05:2" , get_datetime_HHMM("05:02")),
        ( "7:29", get_datetime_HHMM("07:29")),
        ("22:01", get_datetime_HHMM("22:01")),
        ("23:59", get_datetime_HHMM("23:59")),
    ]

    for given_str, expected_result in test_cases:
        actual_result = work.parse_time_str(given_str)
        assert datetimes_are_equal(expected_result, actual_result)


def test_get_time_rounded_basic():
    """ Tests for work.get_time_rounded(baseline_time, mode) """

    time_norounding_1 = get_datetime_HHMM("9:15")
    time_norounding_2 = get_datetime_HHMM("15:00")
    time_norounding_3 = get_datetime_HHMM("23:30")

    # mode, baseline_time, expected_result
    test_cases = [
        # No rounding necessary
        (START, time_norounding_1, time_norounding_1),
        (STOP,  time_norounding_1, time_norounding_1),
        (START, time_norounding_2, time_norounding_2),
        (STOP,  time_norounding_3, time_norounding_3),

        # Rounding down (normal)
        (START, get_datetime_HHMM("09:14"), get_datetime_HHMM("09:00")),
        (START, get_datetime_HHMM("20:40"), get_datetime_HHMM("20:30")),
        (START, get_datetime_HHMM("12:25"), get_datetime_HHMM("12:15")),

        # Rounding down (edge: hour boundary)
        (START, get_datetime_HHMM("08:01"), get_datetime_HHMM("08:00")),
        (START, get_datetime_HHMM("21:59"), get_datetime_HHMM("21:45")),

        # Rounding up (normal)
        (STOP, get_datetime_HHMM("13:20"), get_datetime_HHMM("13:30")),
        (STOP, get_datetime_HHMM("19:33"), get_datetime_HHMM("19:45")),
        (STOP, get_datetime_HHMM("23:12"), get_datetime_HHMM("23:15")),

        # Rounding up (edge: hour boundary)
        (STOP, get_datetime_HHMM("05:01"), get_datetime_HHMM("05:15")),
        (STOP, get_datetime_HHMM("02:59"), get_datetime_HHMM("03:00")),
        (STOP, get_datetime_HHMM("18:57"), get_datetime_HHMM("19:00")),

        # Sanity check days and years being handled (normal case, edge case)
        (START,
            dt.datetime.strptime("00:01 12.02.1999", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 12.02.1999", LONG_TIME_FORMAT)),
        (START,
            dt.datetime.strptime("23:59 01.01.2000", LONG_TIME_FORMAT),
            dt.datetime.strptime("23:45 01.01.2000", LONG_TIME_FORMAT)),
        (STOP,
            dt.datetime.strptime("00:14 01.01.2001", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:15 01.01.2001", LONG_TIME_FORMAT)),
        (STOP,
            dt.datetime.strptime("23:55 31.12.2018", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 01.01.2019", LONG_TIME_FORMAT)),
        (STOP,
            dt.datetime.strptime("23:52 01.01.2000", LONG_TIME_FORMAT),
            dt.datetime.strptime("00:00 02.01.2000", LONG_TIME_FORMAT))
    ]

    for mode, baseline_time, expected_result in test_cases:
        actual_result = work.get_time_rounded(baseline_time, mode)
        assert datetimes_are_equal(expected_result, actual_result)

    print_success("test_get_time_rounded_basic")


def test_get_time_rounded_buckets():
    """ Tests for work.get_time_rounded(baseline_time, mode) varying the buckets """

    # A few test cases with different buckets
    test_cases = [
        (START, get_datetime_HHMM("02:59"),  5, get_datetime_HHMM("02:55")),
        (START, get_datetime_HHMM("02:59"), 15, get_datetime_HHMM("02:45")),
        (START, get_datetime_HHMM("02:59"), 30, get_datetime_HHMM("02:30")),
        (START, get_datetime_HHMM("02:59"), 60, get_datetime_HHMM("02:00")),
        (STOP, get_datetime_HHMM("20:03"), 1, get_datetime_HHMM("20:03")),
        (STOP, get_datetime_HHMM("20:03"), 20, get_datetime_HHMM("20:20")),
        (STOP, get_datetime_HHMM("20:03"), 40, get_datetime_HHMM("20:40")),
    ]

    for mode, baseline_time, buckets, expected_result in test_cases:
        actual_result = work.get_time_rounded(baseline_time, mode, buckets=buckets)
        assert datetimes_are_equal(expected_result, actual_result)


def test_timedelta_str():
    """ Tests for work._timedelta_str(minutes) """

    fmt_h_m = lambda x, y: "{} h {} m".format(x, y)
    hour_inputs = [random.randint(0, 20) for i in range(20)]
    minute_inputs = [random.randint(0, 59) for i in range(20)]
    combined_inputs = [(m + (60 * h), h, m) for h, m in zip(hour_inputs, minute_inputs)]

    # input, expected_output
    test_cases = [
        # Cases to always check
        (1, fmt_h_m(0, 1)),
        (59, fmt_h_m(0, 59)),
        (119, fmt_h_m(1, 59)),
        (120, fmt_h_m(2, 0)),
        (121, fmt_h_m(2, 1)),
    ]

    for m in minute_inputs:
        test_cases.append((m, fmt_h_m(0, m)))

    for inp, h, m in combined_inputs:
        test_cases.append((inp, fmt_h_m(h, m)))

    for minutes_input, expected_result in test_cases:
        actual_result = work._timedelta_str(minutes_input)
        assert actual_result == expected_result


### Helpers ###


def get_datetime_HHMM(time_string) -> dt.datetime:
    return dt.datetime.combine(dt.date.today(), dt.datetime.strptime(time_string, "%H:%M").time())


def get_datetime_HHMM_DDMM_YYYY(time_str, date_str, year_str=None) -> dt.datetime:
    if year_str is None:
        year_str = str(dt.date.today().year)
    return dt.datetime.strptime("{} {}{}".format(time_str, date_str, year_str), "%H:%M %d.%m.%Y")


def get_date_DDMM(date_string) -> dt.date:
    return get_date_DDMMYYYY("{}{}".format(date_string, dt.date.today().year))


def get_date_DDMMYYYY(date_string) -> dt.date:
    return dt.datetime.strptime(date_string, "%d.%m.%Y").date()


def datetimes_are_equal(baseline_dt, result_dt):
    return 30 > abs((baseline_dt - result_dt).total_seconds())


def print_error(method_name, expected, actual, result_formatter):
    print("ERROR ({}): Expected: {}, Actual: {}"
        .format(method_name, result_formatter(expected), result_formatter(actual)))


def print_success(method_name):
    print("GOOD ({})".format(method_name))
