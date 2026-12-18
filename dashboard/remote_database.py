"""Securely read the latest SQLite database from the private GitHub data branch."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path
from typing import Any

import requests

DATABASE_URL = "https://api.github.com/repos/utkarshaanduh/Market1/contents/capital_flow.db?ref=data"
SQLITE_HEADER = b"SQLite format 3\x00"


class RemoteDatabaseError(RuntimeError):
    """A safe-to-display error while retrieving or validating the published database."""


def download_database(token: str, session: Any = requests) -> bytes:
    """Download the SQLite blob using a read-only GitHub token; never include the token in errors."""
    if not token.strip():
        raise RemoteDatabaseError("A GitHub read token is not configured.")
    try:
        response = session.get(
            DATABASE_URL,
            headers={
                "Accept": "application/vnd.github.raw+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=(5.0, 30.0),
        )
    except requests.RequestException as exc:
        raise RemoteDatabaseError("Could not reach GitHub to check for the latest database.") from exc
    if response.status_code != 200:
        raise RemoteDatabaseError(f"GitHub could not provide the database (HTTP {response.status_code}).")
    content = response.content
    _validate_database(content)
    return content


def install_database(content: bytes, db_path: str | Path) -> bool:
    """Atomically replace the local copy if the published SQLite database changed."""
    _validate_database(content)
    path = Path(db_path)
    new_digest = hashlib.sha256(content).digest()
    if path.is_file() and hashlib.sha256(path.read_bytes()).digest() == new_digest:
        return False

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return True


def _validate_database(content: bytes) -> None:
    if not content.startswith(SQLITE_HEADER):
        raise RemoteDatabaseError("The downloaded file is not a SQLite database.")
    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(content)
        if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RemoteDatabaseError("The downloaded SQLite database failed its integrity check.")
        connection.execute("SELECT COUNT(*) FROM observation").fetchone()
    except (sqlite3.Error, ValueError) as exc:
        raise RemoteDatabaseError("The downloaded SQLite database is invalid or has an unknown schema.") from exc
    finally:
        connection.close()