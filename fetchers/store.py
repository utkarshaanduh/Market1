"""Writing fetch results to the database and to fetch_log.

All observation writes go through db.database.upsert_observation. One source's rows are written in a
single transaction, so a failure leaves nothing half-written. fetch_log gets one row per source run.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Sequence

from db.database import upsert_observation
from fetchers.base import FetchError, FetchResult, Observation, ValidationError

logger = logging.getLogger(__name__)

MAX_ERROR_CHARS = 500


@dataclass(frozen=True)
class SeriesInfo:
    series_id: int
    unit: str
    source: str


@dataclass
class SourceResult:
    source: str
    status: str  # SUCCESS | PARTIAL | FAILED
    rows_fetched: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    error_message: str | None = None


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_series_index(conn: sqlite3.Connection) -> dict[str, SeriesInfo]:
    rows = conn.execute("SELECT code, series_id, unit, source FROM series").fetchall()
    return {r["code"]: SeriesInfo(r["series_id"], r["unit"], r["source"]) for r in rows}


def latest_observation_dates(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT s.code AS code, MAX(o.obs_date) AS latest
        FROM series s JOIN observation o ON o.series_id = s.series_id
        GROUP BY s.code
        """
    ).fetchall()
    return {r["code"]: r["latest"] for r in rows}


def stored_observation_dates(conn: sqlite3.Connection) -> dict[str, frozenset[str]]:
    rows = conn.execute(
        """
        SELECT s.code AS code, o.obs_date AS obs_date
        FROM series s JOIN observation o ON o.series_id = s.series_id
        """
    ).fetchall()
    dates: dict[str, set[str]] = {}
    for r in rows:
        dates.setdefault(r["code"], set()).add(r["obs_date"])
    return {code: frozenset(d) for code, d in dates.items()}


def write_observations(
    conn: sqlite3.Connection,
    observations: Sequence[Observation],
    index: dict[str, SeriesInfo],
    download_date: str,
) -> tuple[int, int]:
    """Upsert observations. Returns (inserted, updated); unchanged rows count as neither.

    Units are checked against the registry first so a unit mismatch stops the whole batch.
    """
    for obs in observations:
        info = index.get(obs.series_code)
        if info is None:
            raise ValidationError("series is not in the database; sync the registry first")
        if obs.unit != info.unit:
            raise ValidationError("observation unit does not match the registry unit")

    inserted = updated = 0
    with conn:
        for obs in observations:
            info = index[obs.series_code]
            existing = conn.execute(
                "SELECT value, status FROM observation WHERE series_id = ? AND obs_date = ?",
                (info.series_id, obs.obs_date),
            ).fetchone()
            if existing is None:
                inserted += 1
            elif existing["value"] != obs.value or existing["status"] != obs.status:
                updated += 1
            upsert_observation(
                conn,
                series_id=info.series_id,
                obs_date=obs.obs_date,
                value=obs.value,
                download_date=download_date,
                status=obs.status,
                source=info.source,
                unit=info.unit,
            )
    return inserted, updated


def log_fetch(conn: sqlite3.Connection, started_at: str, finished_at: str, result: SourceResult) -> None:
    with conn:
        conn.execute(
            """
            INSERT INTO fetch_log (series_id, source, started_at, finished_at, status,
                                   rows_fetched, rows_inserted, rows_updated, error_message)
            VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result.source, started_at, finished_at, result.status, result.rows_fetched,
                result.rows_inserted, result.rows_updated, result.error_message,
            ),
        )


def ingest(
    conn: sqlite3.Connection,
    index: dict[str, SeriesInfo],
    source: str,
    produce: Callable[[], FetchResult],
    download_date: str,
) -> SourceResult:
    """Run ``produce``, store what it returns, and log the outcome. Never raises for a source failure."""
    started = utc_timestamp()
    try:
        fetched = produce()
        inserted, updated = write_observations(conn, fetched.observations, index, download_date)
        errors = "; ".join(fetched.errors)[:MAX_ERROR_CHARS] or None
        result = SourceResult(
            source=source,
            status="PARTIAL" if fetched.errors else "SUCCESS",
            rows_fetched=len(fetched.observations),
            rows_inserted=inserted,
            rows_updated=updated,
            error_message=errors,
        )
    except FetchError as exc:
        logger.warning("source failed source=%s reason=%s", source, exc)
        result = SourceResult(source=source, status="FAILED", error_message=str(exc)[:MAX_ERROR_CHARS])
    except Exception as exc:  # noqa: BLE001 - one source must never stop the others
        logger.exception("unexpected error source=%s", source)
        result = SourceResult(
            source=source, status="FAILED", error_message=f"unexpected error: {type(exc).__name__}"
        )
    log_fetch(conn, started, utc_timestamp(), result)
    return result
