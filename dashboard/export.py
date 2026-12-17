"""Excel export of the stored history (pandas + XlsxWriter; openpyxl is deliberately not used).

Workbook layout
---------------
* ``History``  : one long-format sheet. One row per stored observation:
                 series_code, domain, date, value, unit, metric_type, status, source, download_date.
* ``Metadata`` : one row per series in scope (including series with no data):
                 series, source, URL, frequency, coverage, metric type, unit, notes, terms/attribution,
                 verified, observations exported, export timestamp.

Rules
-----
* Missing values are blank cells. A NULL value is never written as 0.
* Filters: an optional inclusive ISO date range and an optional set of domain codes.
* Formula injection: every text cell that begins with ``=``, ``+``, ``-`` or ``@`` (or a tab or carriage
  return) gets a leading apostrophe, and the writer is also told not to turn strings into formulas or
  links. Numeric cells are never affected.
* Read-only: this module only reads the database.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import date, datetime, timezone
from typing import Collection, Sequence

import pandas as pd

from dashboard.data import load_metadata, load_points, load_quality_facts
from dashboard.indicators import DomainMeta, SeriesMeta
from dashboard.terms import terms_for
from db.quality import QualityReport, assess_series

HISTORY_SHEET = "History"
METADATA_SHEET = "Metadata"

HISTORY_COLUMNS = [
    "series_code", "domain", "date", "value", "unit", "metric_type", "status", "quality_status",
    "source", "download_date",
]
METADATA_COLUMNS = [
    "series_code", "series_name", "domain", "source", "url", "frequency", "coverage", "metric_type", "unit",
    "notes", "terms_attribution", "verified", "quality_status", "quality_reasons", "observations_exported",
    "export_timestamp_utc",
]

_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def neutralise(text: object) -> object:
    """Prefix an apostrophe to text that a spreadsheet could read as a formula. Non-text is returned as is."""
    if isinstance(text, str) and text.startswith(_FORMULA_TRIGGERS):
        return "'" + text
    return text


def _check_iso(value: str | None, name: str) -> str | None:
    if value is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD)") from exc
    return value


def _verified_text(flag: bool | None) -> str:
    if flag is None:
        return "Unknown"
    return "Yes" if flag else "No"


def _read_rows(conn: sqlite3.Connection | None, start: str | None, end: str | None) -> list[sqlite3.Row]:
    if conn is None:
        return []
    try:
        return conn.execute(
            """
            SELECT s.code AS series_code, o.obs_date AS obs_date, o.value AS value, o.unit AS unit,
                   o.status AS status, o.source AS source, o.download_date AS download_date
            FROM observation o JOIN series s ON s.series_id = o.series_id
            WHERE (? IS NULL OR o.obs_date >= ?) AND (? IS NULL OR o.obs_date <= ?)
            """,
            (start, start, end, end),
        ).fetchall()
    except sqlite3.Error:
        return []  # database without the expected tables: export the (empty) structure


def build_frames(
    conn: sqlite3.Connection | None,
    *,
    start: str | None = None,
    end: str | None = None,
    domain_codes: Collection[str] | None = None,
    now: datetime | None = None,
    metadata: tuple[Sequence[DomainMeta], Sequence[SeriesMeta]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (history, metadata) DataFrames for the filters. Text is already neutralised."""
    start = _check_iso(start, "start")
    end = _check_iso(end, "end")
    if start and end and start > end:
        raise ValueError("start date is after end date")
    now = now or datetime.now(timezone.utc)
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    domains, series = metadata if metadata is not None else load_metadata()
    wanted = None if domain_codes is None else frozenset(domain_codes)
    domain_name = {d.code: d.name for d in domains}
    scope = [s for s in series if wanted is None or s.domain_code in wanted]
    scope_codes = {s.code for s in scope}
    order = {s.code: i for i, s in enumerate(scope)}

    points_by_code = load_points(conn)
    revisions, unit_mismatches = load_quality_facts(conn)
    quality_by_code: dict[str, QualityReport] = {
        s.code: assess_series(
            s,
            points_by_code.get(s.code, ()),
            now.astimezone(timezone.utc).date(),
            revision_count=revisions.get(s.code, 0),
            unit_mismatch_count=unit_mismatches.get(s.code, 0),
        )
        for s in scope
    }

    records = [r for r in _read_rows(conn, start, end) if r["series_code"] in scope_codes]
    records.sort(key=lambda r: (order[r["series_code"]], r["obs_date"]))
    by_code = {s.code: s for s in scope}

    history = pd.DataFrame(
        {
            "series_code": [r["series_code"] for r in records],
            "domain": [domain_name[by_code[r["series_code"]].domain_code] for r in records],
            "date": pd.to_datetime([r["obs_date"] for r in records], format="%Y-%m-%d"),
            "value": pd.array([r["value"] for r in records], dtype="Float64"),  # None -> <NA> -> blank cell
            "unit": [r["unit"] for r in records],
            "metric_type": [by_code[r["series_code"]].metric_type for r in records],
            "status": [r["status"] for r in records],
            "quality_status": [quality_by_code[r["series_code"]].status for r in records],
            "source": [r["source"] for r in records],
            "download_date": pd.to_datetime([r["download_date"] for r in records], format="%Y-%m-%d"),
        },
        columns=HISTORY_COLUMNS,
    )

    counts: dict[str, int] = {}
    for r in records:
        counts[r["series_code"]] = counts.get(r["series_code"], 0) + 1
    meta_rows = [
        {
            "series_code": s.code,
            "series_name": s.name,
            "domain": domain_name[s.domain_code],
            "source": s.source,
            "url": s.url or "",
            "frequency": s.frequency,
            "coverage": s.coverage,
            "metric_type": s.metric_type,
            "unit": s.unit,
            "notes": s.notes or "",
            "terms_attribution": terms_for(s),
            "verified": _verified_text(s.verified),
            "quality_status": quality_by_code[s.code].status,
            "quality_reasons": "; ".join(quality_by_code[s.code].reasons),
            "observations_exported": counts.get(s.code, 0),
            "export_timestamp_utc": stamp,
        }
        for s in scope
    ]
    meta_frame = pd.DataFrame(meta_rows, columns=METADATA_COLUMNS)

    for frame in (history, meta_frame):
        for column in frame.columns:
            if pd.api.types.is_string_dtype(frame[column]) or frame[column].dtype == object:
                frame[column] = frame[column].map(neutralise)
    return history, meta_frame


def export_workbook(
    conn: sqlite3.Connection | None,
    *,
    start: str | None = None,
    end: str | None = None,
    domain_codes: Collection[str] | None = None,
    now: datetime | None = None,
    metadata: tuple[Sequence[DomainMeta], Sequence[SeriesMeta]] | None = None,
) -> bytes:
    """Build the workbook in memory and return the .xlsx bytes."""
    history, meta_frame = build_frames(
        conn, start=start, end=end, domain_codes=domain_codes, now=now, metadata=metadata
    )
    buffer = io.BytesIO()
    with pd.ExcelWriter(
        buffer,
        engine="xlsxwriter",
        date_format="yyyy-mm-dd",
        datetime_format="yyyy-mm-dd",
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False, "in_memory": True}},
    ) as writer:
        history.to_excel(writer, sheet_name=HISTORY_SHEET, index=False, na_rep="")
        meta_frame.to_excel(writer, sheet_name=METADATA_SHEET, index=False, na_rep="")
        wide = {"notes", "terms_attribution", "series_name", "source", "url", "domain"}
        for name, frame in ((HISTORY_SHEET, history), (METADATA_SHEET, meta_frame)):
            sheet = writer.sheets[name]
            sheet.freeze_panes(1, 0)
            for i, column in enumerate(frame.columns):
                sheet.set_column(i, i, 40 if column in wide else (14 if name == HISTORY_SHEET else 22))
    return buffer.getvalue()
