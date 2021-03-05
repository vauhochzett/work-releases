#!/usr/bin/env python3

""" Unit tests for work_dao """

import datetime as dt
import os
import pathlib
import pytest
from typing import List, Optional, Tuple

from work_components.container import Record
from work_components.work_dao import WorkDao


@pytest.fixture
def tmp_work_dao(tmp_path: pathlib.Path):
	return WorkDao(str(tmp_path))


def test_start_stop_cancel(tmp_work_dao: WorkDao):
	""" Basic functionality of start_run(), stop_run(), cancel_run() """

	# start and stop only work on the current date
	base_date: dt.date = dt.date.today()

	# Inactive: Can't stop
	with pytest.raises(RuntimeError):
		tmp_work_dao.stop_run(dt.datetime(2000, 1, 1), "", "")

	# Still inactive, so we can start
	start_time: dt.datetime = dt.datetime.combine(base_date, dt.time(12, 0))
	tmp_work_dao.start_run(start_time=start_time)

	# Cancel run, then we can start again
	tmp_work_dao.cancel_run()
	tmp_work_dao.start_run(start_time=start_time)

	# Already active, so we can't start again
	with pytest.raises(IOError):
		tmp_work_dao.start_run(dt.datetime(2000, 1, 1))

	# Active, so we can stop
	end_time: dt.datetime = dt.datetime.combine(base_date, dt.time(12, 30))
	category: str = "extra/work"
	message: str = "Did some extra work today!"
	tmp_work_dao.stop_run(
		end_time=end_time,
		category=category,
		message=message,
	)

	# Expected outcome: We have an entry from 12:00 to 12:30
	actual_entries: List[Record] = tmp_work_dao.get_entries_date(dt.date(2021, 3, 5))
	expected_entries: List[Record] = [Record(
		start=start_time, end=end_time, category=category, message=message
	)]

	assert actual_entries == expected_entries


def test_add_protocol_entry(tmp_work_dao: WorkDao):
	""" Regression and functionality tests for add_protocol_entry() """

	# End time needs to be after start time
	with pytest.raises(ValueError):
		tmp_work_dao.add_protocol_entry(
			start_time=dt.datetime(2000, 1, 1, 13, 0),
			end_time=dt.datetime(2000, 1, 1, 12, 0),
			category="",
			message=""
		)

	# Start and end time need to lie on the same date
	with pytest.raises(ValueError):
		tmp_work_dao.add_protocol_entry(
			start_time=dt.datetime(2000, 1, 1, 12, 0),
			end_time=dt.datetime(2000, 1, 2, 23, 0),
			category="",
			message=""
		)

	# Any date is possible
	tmp_work_dao.add_protocol_entry(
		start_time=dt.datetime(2010, 11, 12, 12, 10),
		end_time=dt.datetime(2010, 11, 12, 12, 50),
		category="",
		message="",
	)

	# Times may not overlap with an existing entry
	with pytest.raises(RuntimeError):
		# Intentionally use the same category and message, to check if hidden merging happens
		tmp_work_dao.add_protocol_entry(
			start_time=dt.datetime(2010, 11, 12, 12, 30),
			end_time=dt.datetime(2010, 11, 12, 13, 30),
			category="",
			message="",
		)


def test_get_start_time(tmp_work_dao: WorkDao):
	""" Tests for get_start_time() and run_active() """

	# No run active, so we expect False / None
	assert tmp_work_dao.run_active() == False
	assert tmp_work_dao.get_start_time() is None

	start_time: dt.datetime = dt.datetime.now().replace(second=0, microsecond=0)
	tmp_work_dao.start_run(start_time=start_time)

	# Active run, so we expect True / <start_time>
	assert tmp_work_dao.run_active() == True
	assert tmp_work_dao.get_start_time() == start_time


def test_get_entries_has_entry(tmp_work_dao: WorkDao):
	""" Tests for get_entries(), get_entries_date(), has_entry(), protocol_empty() """

	# No entries yet...
	# ...so this should be True
	assert True == tmp_work_dao.protocol_empty()

	# ...so these should all be False
	assert False == tmp_work_dao.has_entry(start_time=dt.datetime(2020, 12, 12, 10, 0))
	assert False == tmp_work_dao.has_entry(
		start_time=dt.datetime.now(),
		end_time=dt.datetime.now() + dt.timedelta(minutes=60),
	)

	# ...so this should return an empty list
	assert [] == tmp_work_dao.get_entries()
	assert [] == tmp_work_dao.get_entries(year=2020, month=12, day=24)

	entry_to_find_2010: Record = Record(
		dt.datetime(2010,  1,  1, 10,  0), dt.datetime(2010,  1,  1, 12,  0), "", ""
	)
	entry_to_find_2025: Record = Record(
		start=dt.datetime(2025,  4, 19, 22, 10),
		end=dt.datetime(2025,  4, 19, 23, 32),
		category="some-extra-work",
		message="This is free-text, right?",
	)
	# Add some entries that we can expect to find later
	for s, e, c, m in [
		# Two entries on the same date
		(dt.datetime(2020, 12, 12, 12,  0), dt.datetime(2020, 12, 12, 12, 12), "", ""),
		(dt.datetime(2020, 12, 12, 12, 30), dt.datetime(2020, 12, 12, 12, 59), "", ""),
		# One on another date of the same month
		(dt.datetime(2020, 12, 24, 18, 25), dt.datetime(2020, 12, 24, 22, 34), "", ""),
		# One on another date of the same year, but a different month
		(dt.datetime(2020,  2, 28,  1, 10), dt.datetime(2020,  2, 28, 21, 12), "", ""),
		# One in another year
		(dt.datetime(2010,  1,  1, 10,  0), dt.datetime(2010,  1,  1, 12,  0), "", ""),
		# One totally different entry, with category and message set
		(entry_to_find_2025.start, entry_to_find_2025.end, entry_to_find_2025.category, entry_to_find_2025.message),
	]:
		tmp_work_dao.add_protocol_entry(start_time=s, end_time=e, category=c, message=m)

	# Now these should match something
	for x, y in [
		# Within an existing entry
		(dt.datetime(2020, 12, 12, 12,  5), None),
		# Leak into from eather side (left, then right)
		(dt.datetime(2020, 12, 12, 10,  0), dt.datetime(2020, 12, 12, 12, 31)),
		(dt.datetime(2020, 12, 12, 12, 58), dt.datetime(2020, 12, 12, 13,  1)),
		# Subsumed by an existing entry
		(dt.datetime(2010,  1,  1, 11,  0), dt.datetime(2010,  1,  1, 11, 30)),
		# Subsumes an existing entry
		(dt.datetime(2010,  1,  1,  1,  0), dt.datetime(2010,  1,  1, 22,  0)),
	]:
		assert True == tmp_work_dao.has_entry(start_time=x, end_time=y)

	# Touching on both sides is allowed, though
	for v, w in [
		# Touch from the left
		(dt.datetime(2020, 12, 12, 10,  0), dt.datetime(2020, 12, 12, 12,  0)),
		# Touch from the right
		(dt.datetime(2020, 12, 12, 12, 12), None),
		(dt.datetime(2020, 12, 12, 12, 12), dt.datetime(2020, 12, 12, 12, 13)),
	]:
		assert False == tmp_work_dao.has_entry(start_time=v, end_time=w)

	# protocol_empty()
	assert False == tmp_work_dao.protocol_empty()

	# get_entries_date()
	assert [entry_to_find_2025] == tmp_work_dao.get_entries_date(date=entry_to_find_2025.start.date())

	# get_entries()
	# Specify all fields to find a specific day
	entry_to_find_2010_date: dt.date = entry_to_find_2010.start.date()
	assert [entry_to_find_2010] == tmp_work_dao.get_entries(
		year=entry_to_find_2010_date.year,
		month=entry_to_find_2010_date.month,
		day=entry_to_find_2010_date.day,
	)

	# Specify year, month, day to find exact date
	assert 2 == len(tmp_work_dao.get_entries(year=2020, month=12, day=12))

	# Specify year and month to find complete month
	assert 3 == len(tmp_work_dao.get_entries(year=2020, month=12))

	# Specify only year for all entries that year
	assert 4 == len(tmp_work_dao.get_entries(year=2020))


def test_get_path_for(tmp_work_dao: WorkDao):
	""" Regression tests for WorkDao()._get_path_for() """

	# _get_path_for(self, year:int = None, month:int = None, day:int = None)

	protocol_dir: str = tmp_work_dao.protocol_directory

	test_cases:List[Tuple[Optional[int], Optional[int], Optional[int], str]] = [
		# Some corner cases
		(2000,  1,  1, os.path.join(protocol_dir, "2000", "01", "01.wprot")),
		(2020,  2, 29, os.path.join(protocol_dir, "2020", "02", "29.wprot")),
		(2100, 12, 31, os.path.join(protocol_dir, "2100", "12", "31.wprot")),
		# Full paths (normal)
		(2019,  3,  9, os.path.join(protocol_dir, "2019", "03", "09.wprot")),
		(2019, 10, 15, os.path.join(protocol_dir, "2019", "10", "15.wprot")),
		# Year + month: Directory, so it ends in a slash
		(1999,  4, None, os.path.join(protocol_dir, "1999", "04/")),
		(2018, 10, None, os.path.join(protocol_dir, "2018", "10/")),
		# Year: Directory, so it ends in a slash
		(1900, None, None, os.path.join(protocol_dir, "1900/")),
		(2099, None, None, os.path.join(protocol_dir, "2099/")),
	]

	for y, m, d, expected_result in test_cases:
		actual_result = tmp_work_dao._get_path_for(year=y, month=m, day=d)
		assert expected_result == actual_result

	# We always need all higher-order values; for month, we need year; for day, we need month and year.
	# Accordingly, these cases should all raise a TypeError.
	throwing_test_cases:List[Tuple[Optional[int], Optional[int], Optional[int]]] = [
		(None, 1, None),
		(None, None, 1),
		(None, 12, 1),
		(2020, None, 25),
	]

	for y, m, d in throwing_test_cases:
		with pytest.raises(TypeError):
			tmp_work_dao._get_path_for(year=y, month=m, day=d)


def test_get_protocol_file_name(tmp_work_dao):
	test_cases:List[Tuple[int, str]] = [
		( 1, "01.wprot"),
		( 5, "05.wprot"),
		( 9, "09.wprot"),
		(10, "10.wprot"),
		(11, "11.wprot"),
		(21, "21.wprot"),
		(29, "29.wprot"),
		(31, "31.wprot"),
	]

	for day_int, expected_result in test_cases:
		actual_result = tmp_work_dao._get_protocol_file_name(day_int)
		assert expected_result == actual_result
