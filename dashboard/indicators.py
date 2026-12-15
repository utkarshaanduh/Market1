"""Change-indicator logic: green/red triangles, domain roll-up and the minimal stale flag.

Pure Python. No Streamlit, no database and no network access here, so every rule below is unit-tested.

What a triangle means
---------------------
For each series the latest PUBLISHED value is compared with the previous PUBLISHED value of the same
series, at the series' own frequency. "Previous" is therefore not always yesterday: a daily series skips
weekends and holidays, a monthly series compares month to month. A row whose value is NULL counts as
not published, and missing is never treated as zero.

The triangle is only the direction of the change (up, down, flat). What that change means depends on the
metric type, so the label changes with it:

* FLOW  : "more inflow / less outflow" (up), "less inflow / more outflow" (down). The sign of the latest
          value itself (net inflow or net outflow) is reported separately in ``flow_sign``.
* LEVEL : "level up" / "level down". A balance rose or fell; that is not necessarily a flow.
* PRICE : "price up" / "price down". Never presented as capital inflow.
* PROXY : "proxy up" / "proxy down". An indirect indicator.

Sign convention for FLOW (fixed here, in ONE place: ``flow_sign``)
------------------------------------------------------------------
A FLOW value stored in the database is positive for net inflow into the asset class and negative for
net outflow. AMFI ("Net Inflow (+ve)/Outflow (-ve)") and NSE/NSDL net buy/sell already follow this.
A loader for any source that uses the opposite sign must flip it before storing. Nothing else in the
dashboard interprets the sign of a FLOW value.

Stale flag (minimal; the full validation checks are sub-task 4 and are NOT done here)
-------------------------------------------------------------------------------------
A series is stale when the age of its latest observation date exceeds ``STALE_AFTER_DAYS`` for its
frequency. It only compares dates. It does not detect gaps inside the history, outliers, unit jumps or
revisions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Mapping, Sequence

# --- Stale windows --------------------------------------------------------------------------------
# Maximum age in days of the latest observation date before a series is called stale. Each value is
# the natural period plus a grace window for publication lag, weekends and holidays:
#   DAILY       1 day  + 4 days  (a weekend plus a market holiday; ECB publishes business days only)
#   WEEKLY      7 days + 5 days  (publication lag of the weekly statement)
#   FORTNIGHTLY 14 days + 7 days
#   MONTHLY     31 days + 15 days (obs_date is month-end; AMFI publishes in the first half of the next month)
#   QUARTERLY   92 days + 45 days (obs_date is quarter-end; the SEBI bulletin lags by 1 to 2 months)
STALE_AFTER_DAYS: Mapping[str, int] = {
    "DAILY": 5,
    "WEEKLY": 12,
    "FORTNIGHTLY": 21,
    "MONTHLY": 46,
    "QUARTERLY": 137,
}


class Direction(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"
    NO_DATA = "NO_DATA"
    NO_PREVIOUS = "NO_PREVIOUS"


SYMBOLS: Mapping[Direction, str] = {
    Direction.UP: "\u25b2",
    Direction.DOWN: "\u25bc",
    Direction.FLAT: "\u25ac",
    Direction.NO_DATA: "\u2013",
    Direction.NO_PREVIOUS: "\u2013",
}
COLOURS: Mapping[Direction, str] = {
    Direction.UP: "green",
    Direction.DOWN: "red",
    Direction.FLAT: "grey",
    Direction.NO_DATA: "grey",
    Direction.NO_PREVIOUS: "grey",
}
DIRECTION_WORDS: Mapping[Direction, str] = {
    Direction.UP: "Up",
    Direction.DOWN: "Down",
    Direction.FLAT: "Flat",
    Direction.NO_DATA: "No data",
    Direction.NO_PREVIOUS: "No previous value",
}

NET_INFLOW = "Net inflow"
NET_OUTFLOW = "Net outflow"
ZERO_FLOW = "Zero net flow"


# --- Input and output types ----------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    """One stored observation. ``value`` is None when the source value is missing."""

    obs_date: str  # ISO YYYY-MM-DD
    value: float | None
    status: str = "final"  # 'final' | 'provisional'


@dataclass(frozen=True)
class SeriesMeta:
    code: str
    name: str
    domain_code: str
    frequency: str
    metric_type: str
    unit: str
    source: str
    coverage: str
    is_primary: bool = False
    notes: str | None = None
    # From config/series.yaml (not stored in the DB). Optional.
    access: str | None = None  # AUTOMATED | MANUAL_UPLOAD | NONE
    url: str | None = None
    verified: bool | None = None


@dataclass(frozen=True)
class DomainMeta:
    code: str
    name: str
    display_order: int
    coverage: str
    coverage_note: str | None = None


@dataclass(frozen=True)
class SeriesIndicator:
    meta: SeriesMeta
    direction: Direction
    latest_value: float | None
    latest_date: str | None
    latest_status: str | None
    previous_value: float | None
    previous_date: str | None
    change: float | None
    pct_change: float | None
    pct_note: str | None  # why pct_change is None when there is a change
    change_label: str  # e.g. "price up", "more inflow / less outflow", "No data"
    flow_sign: str | None  # FLOW series only: Net inflow / Net outflow / Zero net flow
    age_days: int | None
    stale: bool
    provisional: bool
    reason: str | None  # why there is no data / no previous value

    @property
    def has_data(self) -> bool:
        return self.direction is not Direction.NO_DATA

    @property
    def symbol(self) -> str:
        return SYMBOLS[self.direction]

    @property
    def colour(self) -> str:
        return COLOURS[self.direction]


@dataclass(frozen=True)
class DomainRow:
    domain: DomainMeta
    primary: SeriesIndicator | None
    series: tuple[SeriesIndicator, ...]  # every series of the domain, registry order, primary included
    reason: str | None  # shown for no-data and Low-coverage rows

    @property
    def has_data(self) -> bool:
        return self.primary is not None and self.primary.has_data

    @property
    def direction(self) -> Direction:
        return self.primary.direction if self.primary is not None else Direction.NO_DATA

    @property
    def symbol(self) -> str:
        return SYMBOLS[self.direction]

    @property
    def colour(self) -> str:
        return COLOURS[self.direction]

    @property
    def greyed(self) -> bool:
        """Low coverage and no-data rows are shown greyed out."""
        return self.domain.coverage == "Low" or not self.has_data


# --- Rules ----------------------------------------------------------------------------------------


def flow_sign(value: float) -> str:
    """The ONE place the FLOW sign convention is applied: positive = net inflow, negative = net outflow."""
    if value > 0:
        return NET_INFLOW
    if value < 0:
        return NET_OUTFLOW
    return ZERO_FLOW  # a reported zero, which is different from missing


def change_label(metric_type: str, direction: Direction) -> str:
    """Words for the change, honest about the metric type. A price or level move is never an inflow."""
    if direction is Direction.NO_DATA:
        return "No data"
    if direction is Direction.NO_PREVIOUS:
        return "No previous value"
    if metric_type == "FLOW":
        return {
            Direction.UP: "more inflow / less outflow",
            Direction.DOWN: "less inflow / more outflow",
            Direction.FLAT: "flow unchanged",
        }[direction]
    word = {"LEVEL": "level", "PRICE": "price", "PROXY": "proxy"}[metric_type]
    return {
        Direction.UP: f"{word} up",
        Direction.DOWN: f"{word} down",
        Direction.FLAT: f"{word} unchanged",
    }[direction]


def no_data_reason(meta: SeriesMeta) -> str:
    if meta.access == "MANUAL_UPLOAD":
        return "No data - waiting for a manual upload of the official file (no permitted automated route)."
    if meta.access == "NONE":
        return "No data - no permitted source route was found."
    if meta.access == "AUTOMATED":
        return "No data - the automated fetch has not stored any rows for this series yet."
    return "No data - nothing is stored for this series."


def _as_date(iso: str) -> date:
    return date.fromisoformat(iso)


def is_stale(frequency: str, latest_date: str, today: date) -> tuple[bool, int]:
    """Return (stale, age in days). A date in the future gives a negative age and is not stale."""
    age = (today - _as_date(latest_date)).days
    return age > STALE_AFTER_DAYS[frequency], age


def _is_published(point: Point) -> bool:
    return point.value is not None and math.isfinite(point.value)


def compute_indicator(meta: SeriesMeta, points: Sequence[Point], today: date) -> SeriesIndicator:
    """Latest vs previous published value for one series. ``points`` may be in any order."""
    published = sorted((p for p in points if _is_published(p)), key=lambda p: p.obs_date)

    if not published:
        return SeriesIndicator(
            meta=meta, direction=Direction.NO_DATA, latest_value=None, latest_date=None,
            latest_status=None, previous_value=None, previous_date=None, change=None, pct_change=None,
            pct_note=None, change_label=change_label(meta.metric_type, Direction.NO_DATA),
            flow_sign=None, age_days=None, stale=False, provisional=False, reason=no_data_reason(meta),
        )

    latest = published[-1]
    assert latest.value is not None  # _is_published guarantees it
    stale, age = is_stale(meta.frequency, latest.obs_date, today)
    sign = flow_sign(latest.value) if meta.metric_type == "FLOW" else None
    provisional = latest.status == "provisional"

    if len(published) < 2:
        return SeriesIndicator(
            meta=meta, direction=Direction.NO_PREVIOUS, latest_value=latest.value,
            latest_date=latest.obs_date, latest_status=latest.status, previous_value=None,
            previous_date=None, change=None, pct_change=None, pct_note=None,
            change_label=change_label(meta.metric_type, Direction.NO_PREVIOUS), flow_sign=sign,
            age_days=age, stale=stale, provisional=provisional,
            reason="Only one published value so far, so there is nothing to compare with.",
        )

    previous = published[-2]
    assert previous.value is not None
    change = latest.value - previous.value
    if math.isclose(latest.value, previous.value, rel_tol=1e-9, abs_tol=1e-12):
        direction = Direction.FLAT
        change = 0.0
    else:
        direction = Direction.UP if change > 0 else Direction.DOWN

    pct: float | None
    pct_note: str | None
    if previous.value > 0:
        pct, pct_note = change / previous.value * 100.0, None
    else:
        # A percentage against a zero or negative base is meaningless (and divides by zero at 0).
        pct, pct_note = None, "n/a: previous value is zero or negative"

    return SeriesIndicator(
        meta=meta, direction=direction, latest_value=latest.value, latest_date=latest.obs_date,
        latest_status=latest.status, previous_value=previous.value, previous_date=previous.obs_date,
        change=change, pct_change=pct, pct_note=pct_note,
        change_label=change_label(meta.metric_type, direction), flow_sign=sign, age_days=age,
        stale=stale, provisional=provisional, reason=None,
    )


def build_domain_rows(
    domains: Sequence[DomainMeta],
    series: Sequence[SeriesMeta],
    points_by_code: Mapping[str, Sequence[Point]],
    today: date,
) -> list[DomainRow]:
    """One row per domain, ordered by display_order, driven by the is_primary series."""
    by_domain: dict[str, list[SeriesIndicator]] = {}
    for meta in series:
        indicator = compute_indicator(meta, points_by_code.get(meta.code, ()), today)
        by_domain.setdefault(meta.domain_code, []).append(indicator)

    rows: list[DomainRow] = []
    for domain in sorted(domains, key=lambda d: d.display_order):
        indicators = tuple(by_domain.get(domain.code, ()))
        primary = next((i for i in indicators if i.meta.is_primary), None)
        has_data = primary is not None and primary.has_data
        reason: str | None = None
        if not indicators:
            reason = domain.coverage_note or "No series is defined for this domain."
        elif not has_data:
            reason = primary.reason if primary is not None else "No primary series is defined."
        elif domain.coverage == "Low":
            reason = domain.coverage_note
        rows.append(DomainRow(domain=domain, primary=primary, series=indicators, reason=reason))
    return rows
