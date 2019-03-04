#!/usr/bin/env python3
# encoding=utf-8

""" Unit tests for work_dao """

import os
import random
from typing import List, Optional, Tuple

import pytest
from components.work_dao import WorkDao

BASE_DIR = "/dev/null"
PROTOCOL_DIR = BASE_DIR + "/protocol"
WORK_DAO = WorkDao(BASE_DIR)


def test_get_path_for():
	""" Regression tests for WorkDao()._get_path_for() """

	# _get_path_for(self, year:int = None, month:int = None, day:int = None)

	test_cases:List[Tuple[Optional[int], Optional[int], Optional[int], str]] = [
		# Some corner cases
		(2000,  1,  1, os.path.join(PROTOCOL_DIR, "2000", "01", "01.wprot")),
		(2020,  2, 29, os.path.join(PROTOCOL_DIR, "2020", "02", "29.wprot")),
		(2100, 12, 31, os.path.join(PROTOCOL_DIR, "2100", "12", "31.wprot")),
		# Full paths (normal)
		(2019,  3,  9, os.path.join(PROTOCOL_DIR, "2019", "03", "09.wprot")),
		(2019, 10, 15, os.path.join(PROTOCOL_DIR, "2019", "10", "15.wprot")),
		# Year + month: Directory, so it ends in a slash
		(1999,  4, None, os.path.join(PROTOCOL_DIR, "1999", "04/")),
		(2018, 10, None, os.path.join(PROTOCOL_DIR, "2018", "10/")),
		# Year: Directory, so it ends in a slash
		(1900, None, None, os.path.join(PROTOCOL_DIR, "1900/")),
		(2099, None, None, os.path.join(PROTOCOL_DIR, "2099/")),
	]

	for y, m, d, expected_result in test_cases:
		actual_result = WORK_DAO._get_path_for(year=y, month=m, day=d)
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
			WORK_DAO._get_path_for(year=y, month=m, day=d)


def test_get_protocol_file_name():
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
		actual_result = WORK_DAO._get_protocol_file_name(day_int)
		assert expected_result == actual_result
