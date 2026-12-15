"""Manual-upload loader framework.

For sources with no permitted automated route (NSE, NSDL, RBI, SEBI, ...), the user downloads the
official file in a browser and drops it into ``uploads/`` (git-ignored). Each file is matched to exactly
one registered parser. A file that no parser recognises, that two parsers claim, or that has unexpected
columns or units fails loudly: it is logged as FAILED in fetch_log and nothing from it is stored.

Parsers are written only against real sample files. ``PARSERS`` is empty until such samples exist.
See docs/uploads.md for the list of parsers still waiting for samples.
"""

from __future__ import annotations

import logging
import sqlite3
from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path
from typing import Sequence

from fetchers.base import (
    FetchResult, Observation, ParseError, UnrecognisedLayoutError, validate_observations,
)
from fetchers.store import SeriesInfo, SourceResult, ingest
from fetchers.tables import Rows, file_rows

logger = logging.getLogger(__name__)

UPLOAD_DIR = Path("uploads")
SUPPORTED_SUFFIXES = frozenset({".csv", ".xls", ".xlsx"})
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class UploadParser(ABC):
    """Interface for one known file layout."""

    name: str = ""
    series_codes: tuple[str, ...] = ()

    @abstractmethod
    def matches(self, filename: str, sheets: dict[str, Rows]) -> bool:
        """True only if this parser is certain it understands the file (e.g. the header row is exact)."""

    @abstractmethod
    def parse(self, filename: str, sheets: dict[str, Rows]) -> list[Observation]:
        """Return observations in registry units. Raise UnrecognisedLayoutError for unknown columns or units."""


# Real parsers are added here only when a real sample file is in the workspace.
PARSERS: tuple[UploadParser, ...] = ()


def require_header(actual: Sequence[object], expected: Sequence[str], what: str = "header") -> None:
    """Fail unless ``actual`` equals ``expected`` (whitespace and case ignored). No partial matches."""
    got = [" ".join(str(c).split()).lower() for c in actual]
    want = [" ".join(e.split()).lower() for e in expected]
    if got != want:
        raise UnrecognisedLayoutError(f"{what} columns are not the expected ones")


def require_unit(actual: object, expected: str, what: str = "unit") -> None:
    """Fail unless a unit label in the file is the one the parser was written for."""
    if " ".join(str(actual).split()).lower() != expected.lower():
        raise UnrecognisedLayoutError(f"{what} is not the expected one")


def find_upload_files(upload_dir: Path) -> list[Path]:
    """Supported files directly inside ``upload_dir``. Symlinks and other entries are ignored."""
    if not upload_dir.is_dir():
        return []
    return sorted(
        p for p in upload_dir.iterdir()
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )


def load_uploads(
    conn: sqlite3.Connection,
    index: dict[str, SeriesInfo],
    parsers: Sequence[UploadParser],
    upload_dir: Path,
    download_date: str,
    today_iso: str,
) -> list[SourceResult]:
    """Load every supported file in ``upload_dir``. One bad file never stops the others.

    Re-loading the same file is idempotent (same rows, same keys).
    """
    results: list[SourceResult] = []
    for path in find_upload_files(upload_dir):
        source = f"Upload: {path.name}"

        def produce(path: Path = path) -> FetchResult:
            if path.stat().st_size > MAX_UPLOAD_BYTES:
                raise ParseError("file is larger than the allowed size")
            sheets = file_rows(path.read_bytes(), path.suffix)
            matching = [p for p in parsers if p.matches(path.name, sheets)]
            if not matching:
                raise UnrecognisedLayoutError("no parser recognises this file")
            if len(matching) > 1:
                raise UnrecognisedLayoutError("more than one parser recognises this file")
            parser = matching[0]
            observations = parser.parse(path.name, sheets)
            validate_observations(observations, parser.series_codes, date.fromisoformat(today_iso))
            return FetchResult(observations, [])

        results.append(ingest(conn, index, source, produce, download_date))
    return results
