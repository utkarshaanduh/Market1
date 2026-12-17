"""Formatting and table-building for the dashboard. Pure Python (pandas only), no Streamlit imports.

Everything here returns plain text. Streamlit tables show cell text as text, and the few places that use
markdown (headings and captions) pass strings through ``escape_md`` first. Unsafe HTML is never used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

import pandas as pd

from dashboard.indicators import Direction, DomainRow, SeriesIndicator
from db.quality import QualityReport

UNIT_LABELS = {
    "INR_CRORE": "INR crore",
    "INR_LAKH": "INR lakh",
    "INR_MILLION": "INR million",
    "INR_BILLION": "INR billion",
    "INR": "INR",
    "USD": "USD",
    "USD_MILLION": "USD million",
    "USD_BILLION": "USD billion",
    "PERCENT": "%",
    "INDEX_POINTS": "index points",
    "COUNT": "count",
}

TREND_COLOURS = {"green": "#1a7f37", "red": "#cf222e", "grey": "#8c959f"}
GREY_TEXT = "#8c959f"

SUMMARY_COLUMNS = [
    "#", "Domain", "Series", "Trend", "Latest value", "Change", "Change %", "What changed", "Flow sign",
    "Type", "Frequency", "Last observation", "Coverage", "Quality", "Flags", "Source", "Reason / note",
]

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|~$&:])")


def escape_md(text: object) -> str:
    """Backslash-escape markdown punctuation so database/file text is shown literally."""
    return _MD_SPECIAL.sub(r"\\\1", "" if text is None else str(text))


def unit_label(unit: str) -> str:
    return UNIT_LABELS.get(unit, unit)


def format_number(value: float) -> str:
    return f"{value:,.2f}"


def format_value(value: float | None, unit: str) -> str:
    if value is None:
        return "No data"
    return f"{format_number(value)} {unit_label(unit)}"


def format_change(change: float | None, unit: str) -> str:
    if change is None:
        return "\u2013"
    sign = "+" if change > 0 else ""
    return f"{sign}{format_number(change)} {unit_label(unit)}"


def format_pct(ind: SeriesIndicator) -> str:
    if ind.change is None:
        return "\u2013"
    if ind.pct_change is None:
        return "n/a"  # zero or negative base
    sign = "+" if ind.pct_change > 0 else ""
    return f"{sign}{ind.pct_change:.2f}%"


def flags_text(ind: SeriesIndicator) -> str:
    flags = []
    if ind.stale:
        flags.append(f"STALE ({ind.age_days} days old)")
    if ind.provisional:
        flags.append("provisional")
    return ", ".join(flags)


def _reason_text(
    ind: SeriesIndicator, domain_reason: str | None = None, quality: QualityReport | None = None
) -> str:
    parts = []
    if ind.reason:
        parts.append(ind.reason)
    elif domain_reason:
        parts.append(domain_reason)
    if ind.pct_note and ind.change is not None:
        parts.append(f"Change %: {ind.pct_note}.")
    if ind.stale:
        parts.append("Latest observation is older than this frequency allows; the change is not today's.")
    if ind.meta.coverage == "Low" and ind.has_data and not ind.reason and not domain_reason:
        parts.append("Low-coverage series.")
    if quality:
        parts.extend(quality.reasons)
    return " ".join(parts)


def indicator_cells(
    ind: SeriesIndicator, domain_reason: str | None = None, quality: QualityReport | None = None
) -> dict[str, str]:
    """Display cells shared by the domain, series and mutual-fund tables."""
    unit = ind.meta.unit
    return {
        "Trend": ind.symbol,
        "Latest value": format_value(ind.latest_value, unit),
        "Change": format_change(ind.change, unit),
        "Change %": format_pct(ind),
        "What changed": ind.change_label,
        "Flow sign": ind.flow_sign or "",
        "Type": ind.meta.metric_type,
        "Frequency": ind.meta.frequency.capitalize(),
        "Last observation": ind.latest_date or "\u2013",
        "Coverage": ind.meta.coverage,
        "Quality": quality.status if quality else "Unknown",
        "Flags": flags_text(ind),
        "Source": ind.meta.source,
        "Reason / note": _reason_text(ind, domain_reason, quality),
    }


@dataclass(frozen=True)
class StyledTable:
    """A text DataFrame plus what the Streamlit layer needs to colour it."""

    frame: pd.DataFrame
    directions: tuple[Direction, ...]
    greyed: tuple[bool, ...]


def summary_table(
    rows: Sequence[DomainRow], quality_by_code: dict[str, QualityReport] | None = None
) -> StyledTable:
    """One display row per domain. Domains without data show a grey dash and 'No data'."""
    quality_by_code = quality_by_code or {}
    records: list[dict[str, str]] = []
    for row in rows:
        if row.primary is None:
            cells = {
                "Trend": "\u2013", "Latest value": "No data", "Change": "\u2013", "Change %": "\u2013",
                "What changed": "No data", "Flow sign": "", "Type": "\u2013", "Frequency": "\u2013",
                "Last observation": "\u2013", "Coverage": row.domain.coverage, "Quality": "MISSING", "Flags": "",
                "Source": "\u2013", "Reason / note": row.reason or "",
            }
            series_name = "(no series defined)"
        else:
            quality = quality_by_code.get(row.primary.meta.code)
            cells = indicator_cells(row.primary, row.reason, quality)
            cells["Coverage"] = row.domain.coverage  # the domain-level label, as in the plan
            series_name = row.primary.meta.name
        records.append({"#": str(row.domain.display_order), "Domain": row.domain.name, "Series": series_name, **cells})
    frame = pd.DataFrame(records, columns=SUMMARY_COLUMNS)
    return StyledTable(frame, tuple(r.direction for r in rows), tuple(r.greyed for r in rows))


SERIES_COLUMNS = [c for c in SUMMARY_COLUMNS if c not in ("#", "Domain")]


def series_table(
    indicators: Sequence[SeriesIndicator], quality_by_code: dict[str, QualityReport] | None = None
) -> StyledTable:
    """One display row per series (primary marked), used for sub-series and the mutual-fund view."""
    quality_by_code = quality_by_code or {}
    records = []
    for ind in indicators:
        name = ind.meta.name + (" (primary)" if ind.meta.is_primary else "")
        records.append({"Series": name, **indicator_cells(ind, quality=quality_by_code.get(ind.meta.code))})
    frame = pd.DataFrame(records, columns=SERIES_COLUMNS)
    return StyledTable(
        frame, tuple(i.direction for i in indicators), tuple(i.meta.coverage == "Low" or not i.has_data for i in indicators)
    )


def style_table(table: StyledTable):
    """Pandas Styler: coloured triangle column, grey text for Low-coverage and no-data rows."""

    def row_style(row: pd.Series) -> list[str]:
        i = int(row.name)
        out = []
        for column in row.index:
            style = f"color: {GREY_TEXT};" if table.greyed[i] else ""
            if column == "Trend":
                colour = {"UP": "green", "DOWN": "red"}.get(table.directions[i].value, "grey")
                style = f"color: {TREND_COLOURS[colour]}; font-weight: bold;"
            out.append(style)
        return out

    return table.frame.style.apply(row_style, axis=1)
