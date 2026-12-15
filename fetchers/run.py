"""Run the whole ingestion pipeline:  python -m fetchers.run

Runs every enabled automatic fetcher, then loads any files in uploads/. A failing source is logged to
fetch_log and never stops the others. Exit code: 0 if every source succeeded or was skipped, 1 if any
source failed or only partly succeeded.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import Sequence

from db.database import DEFAULT_DB_PATH, init_db
from db.normalize import today_iso
from db.registry import load_registry, series_access, sync_registry
from fetchers.amfi import AmfiMonthlyFetcher
from fetchers.base import FetchContext, Fetcher
from fetchers.ecb import EcbUsdInrFetcher
from fetchers.frankfurter import FrankfurterFetcher
from fetchers.guard import BLOCKED_MESSAGE, network_allowed
from fetchers.http import HttpClient
from fetchers.store import (
    SourceResult, ingest, latest_observation_dates, load_series_index, log_fetch,
    stored_observation_dates, utc_timestamp,
)
from fetchers.uploads import PARSERS, UPLOAD_DIR, UploadParser, load_uploads

logger = logging.getLogger(__name__)

AUTOMATIC_FETCHERS: tuple[Fetcher, ...] = (
    AmfiMonthlyFetcher(),
    EcbUsdInrFetcher(),
    FrankfurterFetcher(),
)


def run_all(
    conn: sqlite3.Connection,
    http: HttpClient,
    *,
    fetchers: Sequence[Fetcher] = AUTOMATIC_FETCHERS,
    parsers: Sequence[UploadParser] = PARSERS,
    upload_dir: Path = UPLOAD_DIR,
    today: date | None = None,
    registry: dict | None = None,
    only: str | None = None,
    include_uploads: bool = True,
) -> list[SourceResult]:
    """Sync the registry, run every enabled fetcher, then the upload loader. Returns one result per source."""
    registry = registry or load_registry()
    sync_registry(conn, registry)
    access = series_access(registry)
    index = load_series_index(conn)
    today = today or date.fromisoformat(today_iso())
    download_date = today.isoformat()
    results: list[SourceResult] = []

    for fetcher in fetchers:
        if only and only.lower() not in fetcher.name.lower():
            continue
        # A fetcher is enabled only if the registry says every one of its series has a permitted automated route.
        if any(access.get(code) != "AUTOMATED" for code in fetcher.series_codes):
            now = utc_timestamp()
            skipped = SourceResult(fetcher.name, "SKIPPED", error_message="series are not marked AUTOMATED")
            log_fetch(conn, now, now, skipped)
            results.append(skipped)
            continue
        # Context is built per fetcher so a fetcher sees what earlier fetchers just stored.
        ctx = FetchContext(
            today=today,
            latest_obs=latest_observation_dates(conn),
            stored_dates=stored_observation_dates(conn),
        )
        results.append(
            ingest(conn, index, fetcher.name, lambda f=fetcher, c=ctx: f.run(http, c), download_date)
        )

    if include_uploads and not only:
        results.extend(
            load_uploads(conn, index, parsers, upload_dir, download_date, today.isoformat())
        )
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fetchers.run", description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite database path")
    parser.add_argument("--only", help="run only fetchers whose name contains this text (skips uploads)")
    parser.add_argument("--no-uploads", action="store_true", help="skip the uploads/ folder")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Off a GitHub-hosted runner no automatic fetcher runs and nothing is logged as FAILED; only
    # uploads/ (local files, no network) are processed.
    blocked = not network_allowed()
    if blocked:
        print(f"NOTE: {BLOCKED_MESSAGE}. Automatic fetchers were not run.")
    conn = init_db(args.db)
    try:
        results = run_all(
            conn, HttpClient(), fetchers=() if blocked else AUTOMATIC_FETCHERS,
            only=args.only, include_uploads=not args.no_uploads,
        )
    finally:
        conn.close()

    for r in results:
        print(
            f"{r.status:8} {r.source}: fetched={r.rows_fetched} inserted={r.rows_inserted} "
            f"updated={r.rows_updated}" + (f" note={r.error_message}" if r.error_message else "")
        )
    if not results:
        print("nothing to run")
    return 1 if any(r.status in ("FAILED", "PARTIAL") for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
