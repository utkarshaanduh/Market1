"""Synthetic tests for the read-only quality rules."""

from dataclasses import replace
from datetime import date

import pytest

from dashboard.data import load_metadata
from dashboard.indicators import Point
from db.quality import QUALITY_THRESHOLDS, assess_series

TODAY = date(2026, 12, 14)
SERIES = {item.code: item for item in load_metadata()[1]}


def points(*rows):
    return [Point(day, value) for day, value in rows]


def test_missing_is_not_zero_or_ok():
    report = assess_series(SERIES["USDINR"], points(("2026-12-10", None)), TODAY)
    assert report.status == "MISSING"
    assert "No finite" in report.reasons[0]


def test_regular_weekends_and_small_holiday_gaps_are_tolerated():
    report = assess_series(
        SERIES["USDINR"],
        points(("2026-12-10", 92.0), ("2026-12-14", 92.1)),
        TODAY,
    )
    assert report.status == "OK"


def test_multiple_missing_weekday_sessions_are_flagged():
    report = assess_series(
        SERIES["USDINR"],
        points(("2026-12-01", 92.0), ("2026-12-08", 92.1)),
        TODAY,
    )
    assert report.status == "GAPS"
    assert "expected publication days" in report.reasons[0]


def test_crypto_requires_each_calendar_day():
    report = assess_series(
        SERIES["BTC_USD_PRICE"],
        points(("2026-12-10", 90000.0), ("2026-12-12", 91000.0)),
        TODAY,
    )
    assert report.status == "GAPS"


def test_monthly_period_gap_is_detected():
    report = assess_series(
        SERIES["MF_NET_FLOW_TOTAL"],
        points(("2026-09-30", 100.0), ("2026-11-30", 110.0)),
        TODAY,
    )
    assert report.status == "GAPS"
    assert "1 monthly observation period" in report.reasons[0]


def test_stale_threshold_is_reused_and_reported():
    report = assess_series(SERIES["USDINR"], points(("2026-11-01", 92.0)), TODAY)
    assert report.status == "STALE"
    assert "days old" in report.reasons[0]


def test_revision_takes_precedence_over_gap_and_staleness():
    report = assess_series(
        SERIES["USDINR"],
        points(("2026-10-01", 90.0), ("2026-10-20", 91.0)),
        TODAY,
        revision_count=2,
    )
    assert report.status == "REVISED"
    assert any("revision(s)" in reason for reason in report.reasons)
    assert any("expected publication days" in reason for reason in report.reasons)
    assert any("days old" in reason for reason in report.reasons)


@pytest.mark.parametrize("metric_type", ["PRICE", "LEVEL", "PROXY"])
def test_large_relative_move_is_suspect(metric_type):
    meta = replace(SERIES["USDINR"], metric_type=metric_type)
    report = assess_series(meta, points(("2026-12-10", 100.0), ("2026-12-11", 160.0)), TODAY)
    assert report.status == "SUSPECT"
    assert any("moved more than" in reason for reason in report.reasons)


def test_unit_mismatch_is_suspect():
    report = assess_series(
        SERIES["USDINR"], points(("2026-12-10", 92.0)), TODAY, unit_mismatch_count=1
    )
    assert report.status == "SUSPECT"
    assert "unit different from the registry" in report.reasons[0]


def test_scale_jump_is_suspect_for_flow_series():
    report = assess_series(
        SERIES["EQ_FII_NET_NSE"],
        points(("2026-12-10", 1.0), ("2026-12-11", 200.0)),
        TODAY,
    )
    assert report.status == "SUSPECT"
    assert any("scale by at least 100x" in reason for reason in report.reasons)


def test_mad_flags_flow_outlier_even_when_baseline_is_flat():
    history = [(f"2026-12-{day:02}", 100.0 + day) for day in range(1, 10)]
    history.append(("2026-12-10", 1000.0))
    report = assess_series(SERIES["EQ_FII_NET_NSE"], points(*history), TODAY)
    assert report.status == "SUSPECT"
    assert any("median/MAD" in reason for reason in report.reasons)


def test_thresholds_are_explicit_and_conservative():
    assert QUALITY_THRESHOLDS["daily_weekday_missing_sessions_tolerated"] == 2
    assert QUALITY_THRESHOLDS["relative_change"] == 0.5
    assert QUALITY_THRESHOLDS["mad_multiplier"] == 8.0