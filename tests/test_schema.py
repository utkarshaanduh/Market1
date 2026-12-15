import pytest

from db.database import SCHEMA_PATH, init_db, upsert_observation
from db.registry import load_registry, sync_registry

EXPECTED_TABLES = {"domain", "series", "observation", "observation_revision", "fetch_log"}


@pytest.fixture()
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def _columns(conn, table):
    return {r["name"]: r for r in conn.execute(f"PRAGMA table_info({table})")}  # table names are constants


def test_tables_created(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert EXPECTED_TABLES <= names


def test_required_columns(conn):
    assert {"frequency", "metric_type", "unit", "source", "coverage"} <= set(_columns(conn, "series"))
    obs = _columns(conn, "observation")
    assert {"value", "obs_date", "download_date", "status", "source", "unit"} <= set(obs)
    assert obs["value"]["notnull"] == 0  # nullable: missing is NULL, never zero
    assert {"status", "started_at", "rows_fetched"} <= set(_columns(conn, "fetch_log"))


def test_init_is_idempotent(conn):
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def _series_id(conn):
    registry = load_registry()
    sync_registry(conn, registry)
    return conn.execute("SELECT series_id FROM series WHERE code = 'EQ_FII_NET_NSE'").fetchone()[0]


def _obs(conn, sid, value, status="provisional", download="2026-12-14"):
    upsert_observation(
        conn, series_id=sid, obs_date="2026-12-12", value=value,
        download_date=download, status=status, source="test", unit="INR_CRORE",
    )


def test_upsert_is_idempotent_and_records_revisions(conn):
    sid = _series_id(conn)
    _obs(conn, sid, 100.5)
    _obs(conn, sid, 100.5, download="2026-12-15")  # same data re-run: no duplicate, no revision
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM observation_revision").fetchone()[0] == 0

    _obs(conn, sid, 120.0, status="final", download="2026-12-16")  # revised value
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1
    rev = conn.execute("SELECT * FROM observation_revision").fetchone()
    assert (rev["old_value"], rev["new_value"]) == (100.5, 120.0)
    assert (rev["old_status"], rev["new_status"]) == ("provisional", "final")


def test_missing_value_stored_as_null_not_zero(conn):
    sid = _series_id(conn)
    _obs(conn, sid, None)
    assert conn.execute("SELECT value FROM observation").fetchone()[0] is None
    _obs(conn, sid, 5.0)  # NULL -> value is recorded as a revision
    assert conn.execute("SELECT old_value FROM observation_revision").fetchone()[0] is None


def test_constraints_reject_bad_data(conn):
    sid = _series_id(conn)
    with pytest.raises(Exception):
        upsert_observation(conn, series_id=sid, obs_date="12/12/2026", value=1.0,
                           download_date="2026-12-14", status="final", source="t", unit="INR_CRORE")
    with pytest.raises(Exception):
        upsert_observation(conn, series_id=sid, obs_date="2026-12-12", value=1.0,
                           download_date="2026-12-14", status="unknown", source="t", unit="INR_CRORE")
    with pytest.raises(Exception):
        upsert_observation(conn, series_id=9999, obs_date="2026-12-12", value=1.0,
                           download_date="2026-12-14", status="final", source="t", unit="INR_CRORE")
