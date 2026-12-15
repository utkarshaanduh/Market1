"""Load the YAML series registry, validate it, and sync it into the database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import yaml

from db.normalize import KNOWN_UNITS

REGISTRY_PATH = Path(__file__).resolve().parent.parent / "config" / "series.yaml"

FREQUENCIES = frozenset({"DAILY", "WEEKLY", "FORTNIGHTLY", "MONTHLY", "QUARTERLY"})
METRIC_TYPES = frozenset({"FLOW", "LEVEL", "PRICE", "PROXY"})
COVERAGE_LABELS = frozenset({"High", "Medium", "Low"})
EXPECTED_DOMAIN_COUNT = 15


def load_registry(path: str | Path = REGISTRY_PATH) -> dict:
    """Parse and validate the registry. Raises ValueError describing the first problem found."""
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    validate_registry(data)
    return data


def validate_registry(data: object) -> None:
    if not isinstance(data, dict) or not isinstance(data.get("domains"), list):
        raise ValueError("registry must contain a 'domains' list")

    domain_codes: set[str] = set()
    orders: set[int] = set()
    series_codes: set[str] = set()

    for dom in data["domains"]:
        code = dom.get("code")
        if not code or code in domain_codes:
            raise ValueError(f"missing or duplicate domain code: {code!r}")
        domain_codes.add(code)
        if dom.get("coverage") not in COVERAGE_LABELS:
            raise ValueError(f"domain {code}: invalid coverage")
        order = dom.get("display_order")
        if not isinstance(order, int) or order in orders:
            raise ValueError(f"domain {code}: invalid or duplicate display_order")
        orders.add(order)

        series = dom.get("series")
        if not isinstance(series, list):
            raise ValueError(f"domain {code}: 'series' must be a list (may be empty)")
        primaries = 0
        for s in series:
            scode = s.get("code")
            if not scode or scode in series_codes:
                raise ValueError(f"missing or duplicate series code: {scode!r}")
            series_codes.add(scode)
            if s.get("frequency") not in FREQUENCIES:
                raise ValueError(f"series {scode}: invalid frequency")
            if s.get("metric_type") not in METRIC_TYPES:
                raise ValueError(f"series {scode}: invalid metric_type")
            if s.get("coverage") not in COVERAGE_LABELS:
                raise ValueError(f"series {scode}: invalid coverage")
            if s.get("unit") not in KNOWN_UNITS:
                raise ValueError(f"series {scode}: unknown unit")
            if not s.get("source") or not s.get("name"):
                raise ValueError(f"series {scode}: name and source are required")
            primaries += 1 if s.get("is_primary") else 0
        if series and primaries != 1:
            raise ValueError(f"domain {code}: exactly one primary series required")


ACCESS_VALUES = frozenset({"AUTOMATED", "MANUAL_UPLOAD", "NONE"})


def series_access(registry: dict) -> dict[str, str]:
    """Map series code -> access route (AUTOMATED | MANUAL_UPLOAD | NONE), read from the YAML.

    ``access`` is deliberately not a DB column: it is configuration that describes how a series is
    obtained, not data. Raises ValueError for a series with a missing or unknown value.
    """
    result: dict[str, str] = {}
    for dom in registry["domains"]:
        for s in dom["series"]:
            access = s.get("access")
            if access not in ACCESS_VALUES:
                raise ValueError(f"series {s['code']}: missing or invalid access")
            result[s["code"]] = access
    return result


def sync_registry(conn: sqlite3.Connection, registry: dict) -> None:
    """Upsert domains and series from the registry. Idempotent; never touches observations."""
    for dom in registry["domains"]:
        conn.execute(
            """
            INSERT INTO domain (code, name, display_order, coverage, coverage_note)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (code) DO UPDATE SET
                name = excluded.name,
                display_order = excluded.display_order,
                coverage = excluded.coverage,
                coverage_note = excluded.coverage_note
            """,
            (dom["code"], dom["name"], dom["display_order"], dom["coverage"], dom.get("coverage_note")),
        )
        domain_id = conn.execute("SELECT domain_id FROM domain WHERE code = ?", (dom["code"],)).fetchone()[0]
        for s in dom["series"]:
            conn.execute(
                """
                INSERT INTO series (code, domain_id, name, frequency, metric_type, unit, source,
                                    coverage, is_primary, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (code) DO UPDATE SET
                    domain_id = excluded.domain_id,
                    name = excluded.name,
                    frequency = excluded.frequency,
                    metric_type = excluded.metric_type,
                    unit = excluded.unit,
                    source = excluded.source,
                    coverage = excluded.coverage,
                    is_primary = excluded.is_primary,
                    notes = excluded.notes
                """,
                (
                    s["code"], domain_id, s["name"], s["frequency"], s["metric_type"], s["unit"],
                    s["source"], s["coverage"], 1 if s.get("is_primary") else 0, s.get("notes"),
                ),
            )
    conn.commit()
