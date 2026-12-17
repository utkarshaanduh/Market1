"""AMFI monthly report fetcher (MF_NET_FLOW_TOTAL, MF_AUM_TOTAL, GOLD_ETF_NET_FLOW).

Route confirmed in docs/sources.md: https://portal.amfiindia.com/spages/am<mon><year>repo.xls.
Rows are located by their label ("Grand Total", "Gold ETF") and columns by their header text, never by
position. The reported date is cross-checked against the month requested. Terms: personal and
non-commercial use; only three figures a month are stored, never the file.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from db.normalize import to_inr_crore, to_iso_date
from fetchers.base import (
    FetchContext, FetchError, Fetcher, Observation, ParseError, ParseResult, Payload,
    UnrecognisedLayoutError,
)
from fetchers.tables import Rows, workbook_rows

BASE_URL = "https://portal.amfiindia.com/spages/"
MAX_MONTHS_PER_RUN = 6
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_AS_ON = re.compile(r"as on\s+(.+?)\s*\(", re.IGNORECASE)

NET_FLOW = "MF_NET_FLOW_TOTAL"
AUM = "MF_AUM_TOTAL"
GOLD_ETF = "GOLD_ETF_NET_FLOW"


def report_url(year: int, month: int) -> str:
    return f"{BASE_URL}am{_MONTHS[month - 1]}{year}repo.xls"


def month_end(year: int, month: int) -> date:
    first_next = date(year + (month == 12), month % 12 + 1, 1)
    return first_next - timedelta(days=1)


def _previous_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def candidate_months(ctx: FetchContext) -> list[tuple[int, int]]:
    """Months in the recent window whose three series are not all stored yet, oldest first.

    Working from what is stored (not from the latest date) means a month that failed once is retried
    on the next run instead of staying a permanent gap. AMFI reports are final when published, so a
    fully stored month is never requested again. The window is at most MAX_MONTHS_PER_RUN months.
    """
    last = _previous_month(ctx.today.year, ctx.today.month)  # the current month is never published yet
    window = max(1, min(MAX_MONTHS_PER_RUN, ctx.backfill_days // 30))
    start = last
    for _ in range(window - 1):
        start = _previous_month(*start)
    months: list[tuple[int, int]] = []
    cursor = start
    while cursor <= last:
        end = month_end(*cursor).isoformat()
        if any(end not in ctx.stored_dates.get(code, frozenset()) for code in (NET_FLOW, AUM, GOLD_ETF)):
            months.append(cursor)
        cursor = _next_month(*cursor)
    return months


def _norm(cell: Any) -> str:
    return " ".join(str(cell).split())


class AmfiMonthlyFetcher(Fetcher):
    name = "AMFI Monthly Report"
    series_codes = (NET_FLOW, AUM, GOLD_ETF)

    def fetch(self, http: Any, ctx: FetchContext) -> Payload:
        payload = Payload()
        months = candidate_months(ctx)
        for position, (year, month) in enumerate(months):
            label = f"{year}-{month:02d}"
            try:
                content = http.get(report_url(year, month), allow_404=True)
            except FetchError as exc:
                payload.errors.append(f"{label}: {exc}")
                break  # the server is failing; do not keep asking
            if content is None:
                if position != len(months) - 1:  # the newest month may simply not be published yet
                    payload.errors.append(f"{label}: report not found")
                continue
            payload.items[label] = content
        if not payload.items and payload.errors:
            raise FetchError("; ".join(payload.errors))
        return payload

    def parse(self, payload: Payload, ctx: FetchContext) -> ParseResult:
        result = ParseResult()
        for label, content in payload.items.items():
            year, month = int(label[:4]), int(label[5:])
            try:
                result.observations.extend(parse_month(find_report_sheet(workbook_rows(content)), year, month))
            except ParseError as exc:
                result.errors.append(f"{label}: {exc}")
        if not result.observations and result.errors:
            raise ParseError("; ".join(result.errors))
        return result


def _header_location(rows: Rows) -> tuple[int, int] | None:
    matches: list[tuple[int, int]] = []
    for row_index, row in enumerate(rows):
        cells = [_norm(cell).lower() for cell in row]
        scheme_columns = [i for i, cell in enumerate(cells) if cell.startswith("scheme name")]
        net_columns = [i for i, cell in enumerate(cells) if cell.startswith("net inflow")]
        aum_columns = [i for i, cell in enumerate(cells) if cell.startswith("net assets under management as on")]
        if len(scheme_columns) == len(net_columns) == len(aum_columns) == 1:
            matches.append((row_index, scheme_columns[0]))
    return matches[0] if len(matches) == 1 else None


def find_report_sheet(sheets: dict[str, Rows]) -> Rows:
    """The sheet with the scheme table. AMFI has renamed it between months (e.g. 'MCR', 'MCR Monthly
    Report', 'MCR_MonthlyReport'), so it is found by its header row, not its name."""
    matches = [rows for rows in sheets.values() if _header_location(rows) is not None]
    if len(matches) != 1:
        raise UnrecognisedLayoutError("scheme table sheet not found exactly once")
    return matches[0]


def parse_month(rows: Rows, year: int, month: int) -> list[Observation]:
    """Extract the three series from the monthly sheet. Raises ParseError on any unexpected layout."""
    header_location = _header_location(rows)
    if header_location is None:
        raise UnrecognisedLayoutError("header row not found")
    header_index, scheme_col = header_location
    header = [_norm(c) for c in rows[header_index]]

    net_cols = [i for i, h in enumerate(header) if h.lower().startswith("net inflow")]
    aum_cols = [i for i, h in enumerate(header) if h.lower().startswith("net assets under management as on")]
    if len(net_cols) != 1 or len(aum_cols) != 1:
        raise UnrecognisedLayoutError("net inflow or net AUM column not found exactly once")
    net_col, aum_col = net_cols[0], aum_cols[0]
    for col in (net_col, aum_col):
        if "(inr in crore)" not in header[col].lower():
            raise UnrecognisedLayoutError("column unit is not INR in crore")

    as_on = _AS_ON.search(header[aum_col])
    if as_on is None:
        raise UnrecognisedLayoutError("report date not found in AUM header")
    try:
        reported = to_iso_date(as_on.group(1))
    except ValueError as exc:
        raise UnrecognisedLayoutError("report date in AUM header is not understood") from exc
    obs_date = month_end(year, month).isoformat()
    if reported != obs_date:
        raise ParseError("report date does not match the month requested")

    grand = _single_row(rows[header_index + 1:], "grand total", scheme_col)
    gold = _single_row(rows[header_index + 1:], "gold etf", scheme_col)

    return [
        Observation(NET_FLOW, obs_date, _crore(grand, net_col), "final", "INR_CRORE"),
        Observation(AUM, obs_date, _crore(grand, aum_col), "final", "INR_CRORE"),
        Observation(GOLD_ETF, obs_date, _crore(gold, net_col), "final", "INR_CRORE"),
    ]


def _single_row(rows: Rows, label: str, scheme_col: int) -> list[Any]:
    matches = [r for r in rows if len(r) > scheme_col and _norm(r[scheme_col]).lower() == label]
    if len(matches) != 1:
        raise UnrecognisedLayoutError(f"row {label!r} not found exactly once")
    return matches[0]


def _crore(row: list[Any], col: int) -> float | None:
    if col >= len(row):
        raise UnrecognisedLayoutError("row is shorter than the header")
    try:
        return to_inr_crore(row[col], "INR_CRORE")
    except ValueError as exc:
        raise ParseError("a figure is not numeric") from exc
