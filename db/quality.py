"""Read-only data quality rules for stored observations."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Sequence

from dashboard.indicators import Point, SeriesMeta, is_stale

QUALITY_THRESHOLDS = {
    "daily_weekday_missing_sessions_tolerated": 2,
    "weekly_gap_days": 14,
    "fortnightly_gap_days": 28,
    "relative_change": 0.50,
    "scale_jump_factor": 100.0,
    "mad_multiplier": 8.0,
    "minimum_baseline_changes": 8,
}


@dataclass(frozen=True)
class QualityReport:
    status: str
    reasons: tuple[str, ...]


def _published(points: Sequence[Point]) -> list[Point]:
    return sorted(
        (point for point in points if point.value is not None and math.isfinite(point.value)),
        key=lambda point: point.obs_date,
    )


def _daily_gap_count(meta: SeriesMeta, start: date, end: date) -> int:
    missing = 0
    current = start + timedelta(days=1)
    while current < end:
        if meta.code == "BTC_USD_PRICE" or current.weekday() < 5:
            missing += 1
        current += timedelta(days=1)
    return missing


def _gap_reason(meta: SeriesMeta, points: Sequence[Point]) -> str | None:
    dates = [date.fromisoformat(point.obs_date) for point in points]
    for start, end in zip(dates, dates[1:]):
        days = (end - start).days
        if meta.frequency == "DAILY":
            missing = _daily_gap_count(meta, start, end)
            tolerance = 0 if meta.code == "BTC_USD_PRICE" else QUALITY_THRESHOLDS[
                "daily_weekday_missing_sessions_tolerated"
            ]
            if missing > tolerance:
                return (
                    f"{missing} expected publication days are absent between {start.isoformat()} and "
                    f"{end.isoformat()} (tolerance: {tolerance})."
                )
        elif meta.frequency == "WEEKLY" and days > QUALITY_THRESHOLDS["weekly_gap_days"]:
            return f"A weekly observation gap spans {days} days between {start.isoformat()} and {end.isoformat()}."
        elif meta.frequency == "FORTNIGHTLY" and days > QUALITY_THRESHOLDS["fortnightly_gap_days"]:
            return f"A fortnightly observation gap spans {days} days between {start.isoformat()} and {end.isoformat()}."
        elif meta.frequency == "MONTHLY":
            months = (end.year - start.year) * 12 + end.month - start.month
            if months > 1:
                return f"{months - 1} monthly observation period(s) are absent between {start} and {end}."
        elif meta.frequency == "QUARTERLY":
            start_quarter = start.year * 4 + (start.month - 1) // 3
            end_quarter = end.year * 4 + (end.month - 1) // 3
            quarters = end_quarter - start_quarter
            if quarters > 1:
                return f"{quarters - 1} quarterly observation period(s) are absent between {start} and {end}."
    return None


def _suspect_reasons(meta: SeriesMeta, points: Sequence[Point]) -> list[str]:
    reasons: list[str] = []
    values = [point.value for point in points]
    if len(values) < 2:
        return reasons

    previous, latest = values[-2:]
    assert previous is not None and latest is not None
    if previous != 0 and latest != 0:
        ratio = max(abs(previous), abs(latest)) / min(abs(previous), abs(latest))
        if ratio >= QUALITY_THRESHOLDS["scale_jump_factor"]:
            reasons.append(
                f"The latest value changes scale by at least {QUALITY_THRESHOLDS['scale_jump_factor']:g}x "
                "from the previous observation."
            )
    if meta.metric_type != "FLOW" and previous != 0:
        relative_change = abs(latest - previous) / abs(previous)
        if relative_change > QUALITY_THRESHOLDS["relative_change"]:
            reasons.append(
                f"The latest {meta.metric_type.lower()} value moved more than "
                f"{QUALITY_THRESHOLDS['relative_change']:.0%} from the previous observation."
            )

    changes = [abs(right - left) for left, right in zip(values, values[1:])]
    baseline = changes[:-1]
    if len(baseline) >= QUALITY_THRESHOLDS["minimum_baseline_changes"]:
        center = median(baseline)
        deviation = median([abs(change - center) for change in baseline])
        latest_change = changes[-1]
        if latest_change > center and (
            deviation == 0
            or latest_change - center > QUALITY_THRESHOLDS["mad_multiplier"] * 1.4826 * deviation
        ):
            reasons.append("The latest change is an outlier against the historical median/MAD baseline.")
    return reasons


def assess_series(
    meta: SeriesMeta,
    points: Sequence[Point],
    today: date,
    *,
    revision_count: int = 0,
    unit_mismatch_count: int = 0,
) -> QualityReport:
    """Return a deterministic quality status without modifying observations."""
    published = _published(points)
    if not published:
        return QualityReport("MISSING", ("No finite, non-missing observations are stored.",))

    reasons: list[str] = []
    suspect = _suspect_reasons(meta, published)
    if unit_mismatch_count:
        suspect.append(f"{unit_mismatch_count} stored observation(s) use a unit different from the registry.")
    reasons.extend(suspect)

    if revision_count:
        reasons.append(f"{revision_count} stored revision(s) changed a value or publication status.")

    gap = _gap_reason(meta, published)
    if gap:
        reasons.append(gap)

    stale, age = is_stale(meta.frequency, published[-1].obs_date, today)
    if stale:
        reasons.append(f"The latest observation is {age} days old, beyond the frequency threshold.")

    if suspect:
        status = "SUSPECT"
    elif revision_count:
        status = "REVISED"
    elif gap:
        status = "GAPS"
    elif stale:
        status = "STALE"
    else:
        status = "OK"
    return QualityReport(status, tuple(reasons))