"""Tests des plages de pages (section 4.3)."""
import pytest

from core.exceptions import ValidationError
from services.pdf_service import parse_page_ranges


def test_basic_ranges():
    assert parse_page_ranges("2-5, 8, 10-12", 12) == [1, 2, 3, 4, 7, 9, 10, 11]


def test_single_and_reversed():
    assert parse_page_ranges("3", 5) == [2]
    assert parse_page_ranges("5-2", 5) == [1, 2, 3, 4]  # bornes inversées tolérées


def test_dedup_and_sort():
    assert parse_page_ranges("1, 1-2, 2", 3) == [0, 1]


def test_out_of_bounds():
    with pytest.raises(ValidationError):
        parse_page_ranges("1-99", 5)
    with pytest.raises(ValidationError):
        parse_page_ranges("0", 5)


def test_invalid_syntax():
    with pytest.raises(ValidationError):
        parse_page_ranges("abc", 5)
    with pytest.raises(ValidationError):
        parse_page_ranges("", 5)
