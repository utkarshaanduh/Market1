"""Tests for dashboard/indicators.py. All data is SYNTHETIC."""

from __future__ import annotations

from datetime import date

import pytest

from dashboard.indicators import (
    NET_INFLOW,
    NET_OUTFLOW,
    STALE_AFTER_DAYS,
    ZERO_FLOW,
    Direction,
    DomainMeta,
    Point,
    SeriesMeta,
    build_domain_rows,
    change_label,
    compute_indicator,
    flow_sign,
    is_stale,
)

TODAY = date(2026, 12, 14)


def meta(code="S", metric="PRICE", freq="DAILY", primary=True, domain="D1", access="AUTOMATED", **kw):
    return SeriesMeta(
        code=code, name=code, domain_code=domain, frequency=freq, metric_type=metric, unit="INR",
        source="Test", coverage="High", is_primary=primary, access=access, **kw,
    )


def pts(*pairs, status="final"):
    return [Point(d, v, status) for d, v in pairs]


def test_up():
    r = compute_indicator(meta(), pts(("2026-12-10", 100.0), ("2026-12-11", 110.0)), TODAY)
    assert r.direction is Direction.UP and r.symbol == "\u25b2" and r.colour == "green"
    assert r.change == pytest.approx(10.0) and r.pct_change == pytest.approx(10.0)
    assert r.previous_date == "2026-12-10" and r.latest_date == "2026-12-11"


def test_down():
    r = compute_indicator(meta(), pts(("2026-12-10", 100.0), ("2026-12-11", 75.0)), TODAY)
    assert r.direction is Direction.DOWN and r.symbol == "\u25bc" and r.colour == "red"
    assert r.change == pytest.approx(-25.0) and r.pct_change == pytest.approx(-25.0)


def test_flat():
    r = compute_indicator(meta(), pts(("2026-12-10", 100.0), ("2026-12-11", 100.0)), TODAY)
    assert r.direction is Direction.FLAT and r.colour == "grey"
    assert r.change == 0.0 and r.pct_change == 0.0


def test_unsorted_input_is_sorted_by_date():
    r = compute_indicator(meta(), pts(("2026-12-11", 110.0), ("2026-12-09", 90.0), ("2026-12-10", 100.0)), TODAY)
    assert r.latest_value == 110.0 and r.previous_value == 100.0


def test_no_data_is_grey_dash_with_reason_and_not_zero():
    r = compute_indicator(meta(access="MANUAL_UPLOAD"), [], TODAY)
    assert r.direction is Direction.NO_DATA and r.colour == "grey" and r.symbol == "\u2013"
    assert r.latest_value is None and r.change is None and r.pct_change is None
    assert r.change_label == "No data" and not r.stale and not r.has_data
    assert "manual upload" in r.reason


def test_only_null_values_count_as_no_data():
    r = compute_indicator(meta(), pts(("2026-12-10", None), ("2026-12-11", None)), TODAY)
    assert r.direction is Direction.NO_DATA and r.latest_value is None


def test_reason_depends_on_access_route():
    assert "no permitted source route" in compute_indicator(meta(access="NONE"), [], TODAY).reason
    assert "automated fetch" in compute_indicator(meta(access="AUTOMATED"), [], TODAY).reason


def test_no_previous_single_value():
    r = compute_indicator(meta(), pts(("2026-12-11", 50.0)), TODAY)
    assert r.direction is Direction.NO_PREVIOUS and r.colour == "grey"
    assert r.latest_value == 50.0 and r.change is None and r.pct_change is None
    assert r.has_data and r.change_label == "No previous value"


def test_missing_latest_is_skipped_not_treated_as_zero():
    # The newest row is NULL. The change must use the last two PUBLISHED values, not 0.
    r = compute_indicator(meta(), pts(("2026-12-09", 100.0), ("2026-12-10", 120.0), ("2026-12-11", None)), TODAY)
    assert r.latest_date == "2026-12-10" and r.previous_value == 100.0
    assert r.direction is Direction.UP


def test_non_finite_value_is_not_published():
    r = compute_indicator(meta(), pts(("2026-12-10", 100.0), ("2026-12-11", float("nan"))), TODAY)
    assert r.direction is Direction.NO_PREVIOUS and r.latest_value == 100.0


def test_zero_base_has_no_percent_and_no_division_error():
    r = compute_indicator(meta(), pts(("2026-12-10", 0.0), ("2026-12-11", 5.0)), TODAY)
    assert r.direction is Direction.UP and r.change == 5.0
    assert r.pct_change is None and "zero or negative" in r.pct_note


def test_negative_base_has_no_percent():
    r = compute_indicator(meta(metric="FLOW"), pts(("2026-10-31", -100.0), ("2026-11-30", -50.0)), TODAY)
    assert r.direction is Direction.UP and r.change == pytest.approx(50.0)
    assert r.pct_change is None and r.pct_note


def test_a_real_zero_is_a_value_not_missing():
    r = compute_indicator(meta(), pts(("2026-12-10", 3.0), ("2026-12-11", 0.0)), TODAY)
    assert r.direction is Direction.DOWN and r.latest_value == 0.0


# --- FLOW sign vs change ------------------------------------------------------------------------


def test_flow_sign_single_place():
    assert flow_sign(10.0) == NET_INFLOW
    assert flow_sign(-0.01) == NET_OUTFLOW
    assert flow_sign(0.0) == ZERO_FLOW


def test_flow_sign_is_separate_from_direction():
    # Outflow got smaller: the number rose (UP) but it is still a net outflow.
    r = compute_indicator(meta(metric="FLOW", freq="MONTHLY"), pts(("2026-10-31", -9000.0), ("2026-11-30", -4178.72)), TODAY)
    assert r.direction is Direction.UP and r.flow_sign == NET_OUTFLOW
    assert r.change_label == "more inflow / less outflow"
    # Inflow shrank: the number fell (DOWN) but it is still a net inflow.
    r = compute_indicator(meta(metric="FLOW", freq="MONTHLY"), pts(("2026-10-31", 9000.0), ("2026-11-30", 4000.0)), TODAY)
    assert r.direction is Direction.DOWN and r.flow_sign == NET_INFLOW
    assert r.change_label == "less inflow / more outflow"


def test_non_flow_series_have_no_flow_sign():
    for metric in ("LEVEL", "PRICE", "PROXY"):
        r = compute_indicator(meta(metric=metric), pts(("2026-12-10", 1.0), ("2026-12-11", 2.0)), TODAY)
        assert r.flow_sign is None


@pytest.mark.parametrize(
    "metric, up, down",
    [
        ("LEVEL", "level up", "level down"),
        ("PRICE", "price up", "price down"),
        ("PROXY", "proxy up", "proxy down"),
    ],
)
def test_non_flow_labels_never_say_inflow(metric, up, down):
    assert change_label(metric, Direction.UP) == up
    assert change_label(metric, Direction.DOWN) == down
    for d in (Direction.UP, Direction.DOWN, Direction.FLAT):
        assert "flow" not in change_label(metric, d)


def test_flow_labels():
    assert change_label("FLOW", Direction.UP) == "more inflow / less outflow"
    assert change_label("FLOW", Direction.DOWN) == "less inflow / more outflow"


# --- Stale ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "freq, age, stale",
    [
        ("DAILY", 3, False),   # Fri ECB value read on Mon
        ("DAILY", 5, False),
        ("DAILY", 6, True),
        ("WEEKLY", 12, False),
        ("WEEKLY", 13, True),
        ("FORTNIGHTLY", 21, False),
        ("FORTNIGHTLY", 22, True),
        ("MONTHLY", 14, False),   # 2026-11-30 read on 2026-12-14
        ("MONTHLY", 46, False),
        ("MONTHLY", 47, True),
        ("QUARTERLY", 137, False),
        ("QUARTERLY", 138, True),
    ],
)
def test_stale_windows(freq, age, stale):
    latest = date.fromordinal(TODAY.toordinal() - age).isoformat()
    assert is_stale(freq, latest, TODAY) == (stale, age)


def test_all_frequencies_have_a_window():
    assert set(STALE_AFTER_DAYS) == {"DAILY", "WEEKLY", "FORTNIGHTLY", "MONTHLY", "QUARTERLY"}


def test_stale_flag_on_indicator_and_future_date_is_not_stale():
    old = compute_indicator(meta(), pts(("2026-11-01", 1.0), ("2026-11-02", 2.0)), TODAY)
    assert old.stale and old.age_days == 42
    fresh = compute_indicator(meta(), pts(("2026-12-10", 1.0), ("2026-12-11", 2.0)), TODAY)
    assert not fresh.stale
    future = compute_indicator(meta(), pts(("2026-12-20", 1.0)), TODAY)
    assert not future.stale and future.age_days < 0


def test_no_data_is_never_stale():
    assert compute_indicator(meta(), [], TODAY).stale is False


# --- Provisional ---------------------------------------------------------------------------------


def test_provisional_latest_is_labelled():
    data = [Point("2026-12-13", 10.0, "final"), Point("2026-12-14", 12.0, "provisional")]
    r = compute_indicator(meta(), data, TODAY)
    assert r.provisional and r.latest_status == "provisional"
    r = compute_indicator(meta(), [Point("2026-12-13", 10.0, "provisional"), Point("2026-12-14", 12.0, "final")], TODAY)
    assert not r.provisional


# --- Domain roll-up ------------------------------------------------------------------------------


def _domains():
    return [
        DomainMeta("B", "Second", 2, "Low", "Low note"),
        DomainMeta("A", "First", 1, "High", "High note"),
        DomainMeta("C", "No series", 3, "Low", "No reliable source."),
    ]


def test_rollup_is_ordered_primary_driven_and_shows_subseries():
    series = [
        meta("A_SUB", domain="A", primary=False),
        meta("A_PRI", domain="A", primary=True),
        meta("B_PRI", domain="B", primary=True, access="MANUAL_UPLOAD"),
    ]
    data = {
        "A_SUB": pts(("2026-12-10", 5.0), ("2026-12-11", 1.0)),   # DOWN, must not drive the row
        "A_PRI": pts(("2026-12-10", 1.0), ("2026-12-11", 2.0)),   # UP
    }
    rows = build_domain_rows(_domains(), series, data, TODAY)
    assert [r.domain.code for r in rows] == ["A", "B", "C"]
    a = rows[0]
    assert a.primary.meta.code == "A_PRI" and a.direction is Direction.UP and not a.greyed
    assert [s.meta.code for s in a.series] == ["A_SUB", "A_PRI"]
    assert a.series[0].direction is Direction.DOWN
    assert a.reason is None


def test_rollup_domain_without_series_is_no_data_with_reason():
    rows = build_domain_rows(_domains(), [], {}, TODAY)
    c = rows[2]
    assert c.primary is None and not c.has_data and c.greyed
    assert c.direction is Direction.NO_DATA and c.colour == "grey"
    assert c.reason == "No reliable source."
    assert c.domain.coverage == "Low"


def test_rollup_series_without_data_shows_series_reason():
    series = [meta("B_PRI", domain="B", primary=True, access="NONE")]
    b = build_domain_rows(_domains(), series, {}, TODAY)[1]
    assert not b.has_data and b.greyed and "no permitted source route" in b.reason


def test_rollup_low_coverage_with_data_is_greyed_and_keeps_data():
    series = [meta("B_PRI", domain="B", primary=True)]
    b = build_domain_rows(_domains(), series, {"B_PRI": pts(("2026-12-10", 1.0), ("2026-12-11", 2.0))}, TODAY)[1]
    assert b.has_data and b.greyed and b.reason == "Low note"
    assert b.direction is Direction.UP


def test_rollup_domain_with_data_is_not_greyed():
    series = [meta("A_PRI", domain="A")]
    a = build_domain_rows(_domains(), series, {"A_PRI": pts(("2026-12-10", 1.0))}, TODAY)[0]
    assert a.has_data and not a.greyed and a.direction is Direction.NO_PREVIOUS
