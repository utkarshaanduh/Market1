"""SQLite access helpers. All SQL uses parameterised queries; no values are interpolated into SQL text."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
DEFAULT_DB_PATH = Path("data") / "capital_flow.db"


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced and rows accessible by column name."""
    path = Path(db_path)
    if str(db_path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Create the schema (idempotent) and return an open connection."""
    conn = connect(db_path)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def upsert_observation(
    conn: sqlite3.Connection,
    *,
    series_id: int,
    obs_date: str,
    value: float | None,
    download_date: str,
    status: str,
    source: str,
    unit: str,
) -> None:
    """Insert or update one observation keyed on (series_id, obs_date).

    Re-running with identical data changes nothing of substance. If value or status
    changes, the schema trigger writes the old and new values to observation_revision.
    ``value`` may be None (missing); it is stored as NULL, never as 0.
    """
    conn.execute(
        """
        INSERT INTO observation (series_id, obs_date, value, download_date, status, source, unit)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (series_id, obs_date) DO UPDATE SET
            value = excluded.value,
            download_date = excluded.download_date,
            status = excluded.status,
            source = excluded.source,
            unit = excluded.unit
        """,
        (series_id, obs_date, value, download_date, status, source, unit),
    )
