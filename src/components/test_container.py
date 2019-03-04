#!/usr/bin/env python3
""" Unit tests for util.py """

import datetime as dt
from typing import List, Tuple

import components.container as container
from components.container import Record


def test_sort_and_merge():
	# Corner case: Just one record
	one_record_list:List[Record] = [
		Record(start=dt_today(12, 0), end=dt_today(13, 0)),
	]

	# Corner case: Do nothing
	records_nothing:List[Record] = [
		Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
		Record(start=dt_today(11,  0), end=dt_today(13,  0)), # 1 hour later
		Record(start=dt_today(13,  1), end=dt_today(15, 59)), # 1 minute later (0 -> 1)
		Record(start=dt_today(16,  0), end=dt_today(22, 35)), # 1 minute later (59 -> 0)
		Record(start=dt_today(23,  5), end=dt_today(23, 30)), # 30 minutes later
	]

	# Overlaps, touching, wrong sorting; end is problematic
	records_1:List[Record] = [
		Record(start=dt_today( 9,  0), end=dt_today(10,  0)),
		Record(start=dt_today(11,  0), end=dt_today(13,  1)),
		Record(start=dt_today( 7,  0), end=dt_today( 9, 30)), # Wrong sorting and overlap
		Record(start=dt_today(15, 59), end=dt_today(16,  1)),
		Record(start=dt_today(15,  3), end=dt_today(15, 58)), # Wrong sorting, no overlap
		Record(start=dt_today(15,  0), end=dt_today(15,  3)), # Wrong sorting, touching
	]
	records_1_result:List[Record] = [
		Record(start=dt_today( 7,  0), end=dt_today(10,  0)), # Sort 2 to front, merge with 0
		Record(start=dt_today(11,  0), end=dt_today(13,  1)),
		Record(start=dt_today(15,  0), end=dt_today(15, 58)), # Sort 4 to middle, sort 5 to middle, merge with 4
		Record(start=dt_today(15, 59), end=dt_today(16,  1)),
	]

	# Sorting, merging all, both corners affected; touch, overlap, encompass
	records_2_all:List[Record] = [
		Record(start=dt_today( 8,  0), end=dt_today(10,  1)),
		Record(start=dt_today( 7, 12), end=dt_today( 7, 45)), # Wrong sorting (not repeated below if applicable)
		Record(start=dt_today(23, 50), end=dt_today(23, 59)),
		Record(start=dt_today(12, 20), end=dt_today(12, 21)),
		Record(start=dt_today(10,  1), end=dt_today(12, 20)), # Wrong sorting, touching both 10:01 and 12:20
		Record(start=dt_today( 7,  0), end=dt_today( 7, 55)), # Encompass first
		Record(start=dt_today(14, 17), end=dt_today(14, 47)),
		Record(start=dt_today(14,  0), end=dt_today(14, 30)), # Wrong sorting, overlap left
		Record(start=dt_today(14, 31), end=dt_today(15,  0)), # Wrong sorting, overlap right
		Record(start=dt_today(16,  9), end=dt_today(18, 52)),
		Record(start=dt_today(15,  0), end=dt_today(23, 50)), # Encompass and touch both 15:00 and 23:50
		Record(start=dt_today( 8,  0), end=dt_today(13, 59)), # Encompass with same start
		Record(start=dt_today(13, 58), end=dt_today(23, 59)), # Overlap and encompass with same end
		Record(start=dt_today( 0,  0), end=dt_today( 0, 15)),
		Record(start=dt_today( 0, 12), end=dt_today( 8, 44)), # Total overlap
	]
	records_2_result:List[Record] = [
		Record(start=dt_today( 0,  0), end=dt_today(23, 59)),
	]

	# Corner case: Just sorting
	records_3_sorting:List[Record] = [
		Record(start=dt_today(15,  0), end=dt_today(15, 58)),
		Record(start=dt_today(15, 59), end=dt_today(16,  1)),
		Record(start=dt_today(11,  0), end=dt_today(13,  1)),
		Record(start=dt_today(22, 45), end=dt_today(23, 45)),
		Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
	]
	records_3_result:List[Record] = [
		Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
		Record(start=dt_today(11,  0), end=dt_today(13,  1)),
		Record(start=dt_today(15,  0), end=dt_today(15, 58)),
		Record(start=dt_today(15, 59), end=dt_today(16,  1)),
		Record(start=dt_today(22, 45), end=dt_today(23, 45)),
	]

	# Corner case: Just merging
	records_4_merging:List[Record] = [
		Record(start=dt_today( 4, 30), end=dt_today( 5, 15)), # No merging
		Record(start=dt_today( 7,  0), end=dt_today(10,  0)),
		Record(start=dt_today(10,  0), end=dt_today(11,  1)),
		Record(start=dt_today(11,  0), end=dt_today(14,  0)),
		Record(start=dt_today( 6,  0), end=dt_today(16,  0)),
		Record(start=dt_today(15, 59), end=dt_today(17, 30)),
		Record(start=dt_today(22, 30), end=dt_today(23, 30)), # No merging
	]
	records_4_result:List[Record] = [
		Record(start=dt_today( 4, 30), end=dt_today( 5, 15)),
		Record(start=dt_today( 6,  0), end=dt_today(17, 30)),
		Record(start=dt_today(22, 30), end=dt_today(23, 30)),
	]

	test_cases:List[Tuple[List[Record], List[Record]]] = [
		([],                []),
		(one_record_list,   one_record_list),
		(records_1,         records_1_result),
		(records_nothing,   records_nothing),
		(records_2_all,     records_2_result),
		(records_3_sorting, records_3_result),
		(records_4_merging, records_4_result),
	]

	for input_list, expected_output in test_cases:
		actual_output = container.sort_and_merge(entries=input_list)
		assert expected_output == actual_output


def dt_today(hour:int, minute:int) -> dt.datetime:
	return dt.datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
