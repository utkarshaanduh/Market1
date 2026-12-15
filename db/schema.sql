-- India Capital Flow Monitor: SQLite schema (v1).
-- Conventions:
--   * Dates are ISO 8601 text (YYYY-MM-DD). Timestamps are ISO 8601 UTC text.
--   * Missing data is stored as NULL in observation.value, or the row is absent. Never 0.
--   * Monetary amounts are stored in INR crore where the unit is INR_CRORE (see db/normalize.py).

CREATE TABLE IF NOT EXISTS domain (
    domain_id     INTEGER PRIMARY KEY,
    code          TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    display_order INTEGER NOT NULL UNIQUE,
    coverage      TEXT NOT NULL CHECK (coverage IN ('High', 'Medium', 'Low')),
    coverage_note TEXT
);

CREATE TABLE IF NOT EXISTS series (
    series_id   INTEGER PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE,
    domain_id   INTEGER NOT NULL REFERENCES domain (domain_id),
    name        TEXT NOT NULL,
    frequency   TEXT NOT NULL CHECK (frequency IN ('DAILY', 'WEEKLY', 'FORTNIGHTLY', 'MONTHLY', 'QUARTERLY')),
    metric_type TEXT NOT NULL CHECK (metric_type IN ('FLOW', 'LEVEL', 'PRICE', 'PROXY')),
    unit        TEXT NOT NULL,
    source      TEXT NOT NULL,
    coverage    TEXT NOT NULL CHECK (coverage IN ('High', 'Medium', 'Low')),
    is_primary  INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    notes       TEXT
);
CREATE INDEX IF NOT EXISTS idx_series_domain ON series (domain_id);

CREATE TABLE IF NOT EXISTS observation (
    observation_id INTEGER PRIMARY KEY,
    series_id      INTEGER NOT NULL REFERENCES series (series_id),
    obs_date       TEXT NOT NULL CHECK (obs_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    value          REAL,  -- NULL = missing. Never use 0 as a placeholder.
    download_date  TEXT NOT NULL CHECK (download_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    status         TEXT NOT NULL CHECK (status IN ('provisional', 'final')),
    source         TEXT NOT NULL,
    unit           TEXT NOT NULL,
    UNIQUE (series_id, obs_date)
);
CREATE INDEX IF NOT EXISTS idx_observation_series_date ON observation (series_id, obs_date DESC);

-- History of changes to an existing (series, obs_date) row. Filled by trigger, so every
-- write path records revisions. IS NOT treats NULL as a comparable value.
CREATE TABLE IF NOT EXISTS observation_revision (
    revision_id        INTEGER PRIMARY KEY,
    observation_id     INTEGER NOT NULL REFERENCES observation (observation_id),
    series_id          INTEGER NOT NULL REFERENCES series (series_id),
    obs_date           TEXT NOT NULL,
    old_value          REAL,
    new_value          REAL,
    old_status         TEXT NOT NULL,
    new_status         TEXT NOT NULL,
    old_download_date  TEXT NOT NULL,
    new_download_date  TEXT NOT NULL,
    revised_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_revision_observation ON observation_revision (observation_id);

CREATE TRIGGER IF NOT EXISTS trg_observation_revision
AFTER UPDATE OF value, status ON observation
WHEN OLD.value IS NOT NEW.value OR OLD.status IS NOT NEW.status
BEGIN
    INSERT INTO observation_revision (
        observation_id, series_id, obs_date,
        old_value, new_value, old_status, new_status,
        old_download_date, new_download_date
    ) VALUES (
        OLD.observation_id, OLD.series_id, OLD.obs_date,
        OLD.value, NEW.value, OLD.status, NEW.status,
        OLD.download_date, NEW.download_date
    );
END;

CREATE TABLE IF NOT EXISTS fetch_log (
    fetch_id      INTEGER PRIMARY KEY,
    series_id     INTEGER REFERENCES series (series_id),  -- NULL for source-level runs
    source        TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL CHECK (status IN ('SUCCESS', 'PARTIAL', 'FAILED', 'SKIPPED')),
    rows_fetched  INTEGER NOT NULL DEFAULT 0,
    rows_inserted INTEGER NOT NULL DEFAULT 0,
    rows_updated  INTEGER NOT NULL DEFAULT 0,
    error_message TEXT  -- generic, non-sensitive text only; full detail goes to application logs
);
CREATE INDEX IF NOT EXISTS idx_fetch_log_source_time ON fetch_log (source, started_at DESC);
