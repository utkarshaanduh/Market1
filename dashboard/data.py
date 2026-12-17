"""Read-only data loading for the dashboard and the Excel export. No Streamlit imports.

The dashboard never fetches anything: it only reads ``data/capital_flow.db`` (opened read-only) and the
series registry in ``config/series.yaml``. The registry supplies the structure (15 domains, series,
access route, URL, verified flag), the database supplies the observations and the fetch log. A missing,
empty or half-created database therefore still gives all 15 domains, each showing "No data".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

from dashboard.indicators import DomainMeta, Point, SeriesMeta
from db.database import DEFAULT_DB_PATH
from db.registry import load_registry

HEALTH_FAILURE_LIMIT = 15


@dataclass(frozen=True)
class DbStatus:
    path: str
    state: str  # 'missing' | 'unreadable' | 'empty' | 'ok'
    observation_count: int = 0


@dataclass(frozen=True)
class FetchRun:
    source: str
    started_at: str
    finished_at: str | None
    status: str
    rows_fetched: int
    rows_inserted: int
    rows_updated: int
    error_message: str | None


@dataclass(frozen=True)
class PipelineHealth:
    last_run_started: str | None  # latest started_at over all sources
    last_run_by_source: tuple[FetchRun, ...]
    recent_problems: tuple[FetchRun, ...]  # FAILED and PARTIAL runs, newest first


# --- Connection -----------------------------------------------------------------------------------


def open_readonly(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection | None:
    """Open the database read-only, or return None if the file is missing or not a database."""
    path = Path(db_path)
    if not path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1")  # fails for a file that is not SQLite
        return conn
    except sqlite3.Error:
        return None


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
    return row is not None


def db_status(db_path: str | Path = DEFAULT_DB_PATH) -> DbStatus:
    path = Path(db_path)
    if not path.is_file():
        return DbStatus(str(path), "missing")
    conn = open_readonly(path)
    if conn is None:
        return DbStatus(str(path), "unreadable")
    try:
        if not _has_table(conn, "observation"):
            return DbStatus(str(path), "empty")
        count = conn.execute("SELECT COUNT(*) FROM observation WHERE value IS NOT NULL").fetchone()[0]
        return DbStatus(str(path), "ok" if count else "empty", int(count))
    except sqlite3.Error:
        return DbStatus(str(path), "unreadable")
    finally:
        conn.close()


# --- Metadata (from the registry) -----------------------------------------------------------------


def _clean(text: object) -> str | None:
    """Collapse YAML folded-text whitespace into single spaces."""
    if text is None:
        return None
    return " ".join(str(text).split()) or None


def load_metadata(registry: dict | None = None) -> tuple[list[DomainMeta], list[SeriesMeta]]:
    """Domains (display order) and series (registry order) from config/series.yaml."""
    registry = registry if registry is not None else load_registry()
    domains: list[DomainMeta] = []
    series: list[SeriesMeta] = []
    for dom in sorted(registry["domains"], key=lambda d: d["display_order"]):
        domains.append(
            DomainMeta(
                code=dom["code"], name=dom["name"], display_order=dom["display_order"],
                coverage=dom["coverage"], coverage_note=_clean(dom.get("coverage_note")),
            )
        )
        for s in dom["series"]:
            series.append(
                SeriesMeta(
                    code=s["code"], name=s["name"], domain_code=dom["code"], frequency=s["frequency"],
                    metric_type=s["metric_type"], unit=s["unit"], source=s["source"],
                    coverage=s["coverage"], is_primary=bool(s.get("is_primary")),
                    notes=_clean(s.get("notes")), access=s.get("access"), url=s.get("url"),
                    verified=s.get("verified"),
                )
            )
    return domains, series


# --- Observations ---------------------------------------------------------------------------------


def load_points(conn: sqlite3.Connection | None) -> dict[str, list[Point]]:
    """All stored observations by series code, oldest first. NULL values are kept as ``value=None``."""
    if conn is None:
        return {}
    try:
        if not (_has_table(conn, "observation") and _has_table(conn, "series")):
            return {}
        rows = conn.execute(
            """
            SELECT s.code AS code, o.obs_date AS obs_date, o.value AS value, o.status AS status
            FROM observation o JOIN series s ON s.series_id = o.series_id
            ORDER BY s.code, o.obs_date
            """
        ).fetchall()
    except sqlite3.Error:
        return {}
    points: dict[str, list[Point]] = {}
    for r in rows:
        points.setdefault(r["code"], []).append(Point(r["obs_date"], r["value"], r["status"]))
    return points


def load_quality_facts(conn: sqlite3.Connection | None) -> tuple[dict[str, int], dict[str, int]]:
    """Return revision and stored-unit-mismatch counts by series code, without writing to the DB."""
    if conn is None:
        return {}, {}
    try:
        if not (_has_table(conn, "observation_revision") and _has_table(conn, "series")):
            revisions: dict[str, int] = {}
        else:
            revisions = {
                row["code"]: int(row["count"])
                for row in conn.execute(
                    "SELECT s.code, COUNT(*) AS count FROM observation_revision r "
                    "JOIN series s ON s.series_id = r.series_id GROUP BY s.code"
                )
            }
        if not (_has_table(conn, "observation") and _has_table(conn, "series")):
            unit_mismatches: dict[str, int] = {}
        else:
            unit_mismatches = {
                row["code"]: int(row["count"])
                for row in conn.execute(
                    "SELECT s.code, COUNT(*) AS count FROM observation o "
                    "JOIN series s ON s.series_id = o.series_id "
                    "WHERE o.unit != s.unit GROUP BY s.code"
                )
            }
    except sqlite3.Error:
        return {}, {}
    return revisions, unit_mismatches


def history_frame(points: Sequence[Point], start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Published (non-missing) points as a DataFrame indexed by date, filtered to [start, end] (ISO)."""
    rows = [
        (p.obs_date, p.value, p.status)
        for p in points
        if p.value is not None and (start is None or p.obs_date >= start) and (end is None or p.obs_date <= end)
    ]
    frame = pd.DataFrame(rows, columns=["obs_date", "value", "status"])
    frame["obs_date"] = pd.to_datetime(frame["obs_date"])
    return frame.set_index("obs_date")


def date_bounds(points: Sequence[Point]) -> tuple[str, str] | None:
    dates = [p.obs_date for p in points if p.value is not None]
    return (min(dates), max(dates)) if dates else None


# --- Pipeline health ------------------------------------------------------------------------------


def _run(row: sqlite3.Row) -> FetchRun:
    return FetchRun(
        source=row["source"], started_at=row["started_at"], finished_at=row["finished_at"],
        status=row["status"], rows_fetched=row["rows_fetched"], rows_inserted=row["rows_inserted"],
        rows_updated=row["rows_updated"], error_message=row["error_message"],
    )


def load_pipeline_health(conn: sqlite3.Connection | None) -> PipelineHealth:
    if conn is None:
        return PipelineHealth(None, (), ())
    try:
        if not _has_table(conn, "fetch_log"):
            return PipelineHealth(None, (), ())
        latest = conn.execute(
            """
            SELECT f.* FROM fetch_log f
            WHERE f.fetch_id = (
                SELECT f2.fetch_id FROM fetch_log f2 WHERE f2.source = f.source
                ORDER BY f2.started_at DESC, f2.fetch_id DESC LIMIT 1
            )
            ORDER BY f.source
            """
        ).fetchall()
        problems = conn.execute(
            """
            SELECT * FROM fetch_log WHERE status IN ('FAILED', 'PARTIAL')
            ORDER BY started_at DESC, fetch_id DESC LIMIT ?
            """,
            (HEALTH_FAILURE_LIMIT,),
        ).fetchall()
        last_started = conn.execute("SELECT MAX(started_at) FROM fetch_log").fetchone()[0]
    except sqlite3.Error:
        return PipelineHealth(None, (), ())
    return PipelineHealth(last_started, tuple(_run(r) for r in latest), tuple(_run(r) for r in problems))
