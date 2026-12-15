import math
from datetime import date, datetime

import pytest

from db.normalize import parse_number, to_inr_crore, to_iso_date


@pytest.mark.parametrize("raw", [None, "", " ", "-", "NA", "n/a", "NaN", float("nan")])
def test_missing_is_none_never_zero(raw):
    assert parse_number(raw) is None
    assert to_inr_crore(raw, "INR_CRORE") is None


def test_real_zero_is_preserved():
    assert parse_number("0") == 0.0


@pytest.mark.parametrize(
    "raw,expected",
    [("1,23,456.78", 123456.78), ("(250.5)", -250.5), ("-12", -12.0), (3, 3.0), ("₹ 10", 10.0)],
)
def test_parse_number(raw, expected):
    assert parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["abc", "1.2.3", float("inf"), True, [1]])
def test_parse_number_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_number(raw)


@pytest.mark.parametrize(
    "raw,unit,expected",
    [
        (100, "INR_CRORE", 100.0),
        (100, "INR_LAKH", 1.0),
        (100, "INR_MILLION", 10.0),
        (1, "INR_BILLION", 100.0),
        (10_000_000, "INR", 1.0),
    ],
)
def test_to_inr_crore(raw, unit, expected):
    assert to_inr_crore(raw, unit) == pytest.approx(expected)


def test_unit_errors():
    with pytest.raises(ValueError):
        to_inr_crore(1, "FURLONGS")
    with pytest.raises(ValueError):
        to_inr_crore(1, "PERCENT")


@pytest.mark.parametrize(
    "raw",
    ["2026-12-14", "14-12-2026", "14/12/2026", "14-Dec-2026", "14 December 2026",
     "Dec 14, 2026", "2026-12-14T10:30:00Z", date(2026, 12, 14), datetime(2026, 12, 14, 9, 0)],
)
def test_to_iso_date(raw):
    assert to_iso_date(raw) == "2026-12-14"


@pytest.mark.parametrize("raw", ["", "31/02/2026", "yesterday", None, 20261214])
def test_to_iso_date_rejects(raw):
    with pytest.raises(ValueError):
        to_iso_date(raw)
