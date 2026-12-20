"""Unit tests for ``--pages`` parsing and formatting (FR-12)."""

from __future__ import annotations

import pytest
from doreader.result import UsageError
from doreader.util.pages import format_page_list, format_page_spec, parse_page_spec


def test_none_selects_every_page():
    assert parse_page_spec(None, 5) == [1, 2, 3, 4, 5]
    assert parse_page_spec(None, 0) == []


def test_single_pages_and_inclusive_ranges():
    assert parse_page_spec("1,3-5,9", 10) == [1, 3, 4, 5, 9]
    assert parse_page_spec("7", 7) == [7]


def test_spaces_around_tokens_are_allowed():
    assert parse_page_spec(" 1 , 3 - 4 ", 5) == [1, 3, 4]


def test_requested_order_is_preserved_and_duplicates_removed():
    assert parse_page_spec("5,2", 6) == [5, 2]
    assert parse_page_spec("3,3,1-2", 5) == [3, 1, 2]
    assert parse_page_spec("2-3,1,2", 4) == [2, 3, 1]


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "   ",
        "0",
        "0-2",
        "5-3",
        "11",
        "1-11",
        "1,,2",
        ",1",
        "1,",
        "abc",
        "1-2-3",
        "1.5",
        "-1",
    ],
)
def test_invalid_page_specs_raise_usage_error(spec):
    with pytest.raises(UsageError) as info:
        parse_page_spec(spec, 10)
    assert info.value.code == 2
    assert info.value.hint


def test_page_spec_on_zero_page_document_is_usage_error():
    with pytest.raises(UsageError) as info:
        parse_page_spec("1", 0)
    assert info.value.code == 2


def test_format_page_list_compact_output():
    assert format_page_list([]) == ""
    assert format_page_list([7, 3, 4, 3]) == "3, 4, 7"
    assert format_page_list(range(1, 15)) == "1-14"
    assert format_page_list([1, 2, 3, 9, 10, 15]) == "1, 2, 3, 9, 10, 15"
    assert format_page_list(range(1, 13)) == "1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12"
    assert format_page_list(range(1, 14)) == "1-13"
    assert format_page_list([*range(1, 11), 15, 21, 30]) == "1-10, 15, 21, 30"


def test_format_page_spec_roundtrips_through_parser():
    for pages in ([2, 5, 6], [1, 2, 3, 4], [1, 3, 5, 7], [9], []):
        spec = format_page_spec(pages)
        if not pages:
            assert spec == ""
            continue
        assert " " not in spec
        assert parse_page_spec(spec, 10) == pages


def test_format_page_spec_keeps_unsorted_request_order():
    assert format_page_spec([5, 2]) == "5,2"
    assert format_page_spec([3, 1, 2]) == "3,1,2"
    assert format_page_spec([2, 5, 6, 9]) == "2,5-6,9"


def test_empty_range_fails_for_nonzero_document():
    with pytest.raises(UsageError):
        parse_page_spec("", 3)
