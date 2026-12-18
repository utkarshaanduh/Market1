"""Tests for the private GitHub database reader; all HTTP is mocked."""

from __future__ import annotations

import sqlite3

import pytest
import requests

from dashboard.remote_database import (
    DATABASE_URL,
    RemoteDatabaseError,
    download_database,
    install_database,
)


def sqlite_bytes() -> bytes:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE observation (value REAL)")
    connection.execute("INSERT INTO observation VALUES (12.5)")
    content = connection.serialize()
    connection.close()
    return content


class FakeResponse:
    def __init__(self, status_code: int, content: bytes):
        self.status_code = status_code
        self.content = content


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get(self, url, *, headers, timeout):
        self.calls.append((url, headers, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_download_uses_read_only_contents_request():
    session = FakeSession(FakeResponse(200, sqlite_bytes()))
    content = download_database("test-token", session)
    url, headers, timeout = session.calls[0]
    assert content.startswith(b"SQLite format 3\x00")
    assert url == DATABASE_URL and "ref=data" in url
    assert headers["Authorization"] == "Bearer test-token"
    assert headers["Accept"] == "application/vnd.github.raw+json"
    assert timeout == (5.0, 30.0)


def test_download_rejects_empty_token_without_request():
    session = FakeSession(FakeResponse(200, sqlite_bytes()))
    with pytest.raises(RemoteDatabaseError, match="token is not configured"):
        download_database(" ", session)
    assert session.calls == []


def test_download_returns_generic_error_without_leaking_token():
    token = "secret-test-token"
    session = FakeSession(requests.ConnectionError(token))
    with pytest.raises(RemoteDatabaseError) as raised:
        download_database(token, session)
    assert token not in str(raised.value)


def test_download_rejects_http_error_and_non_sqlite_body():
    with pytest.raises(RemoteDatabaseError, match="HTTP 404"):
        download_database("test-token", FakeSession(FakeResponse(404, b"not found")))
    with pytest.raises(RemoteDatabaseError, match="not a SQLite"):
        download_database("test-token", FakeSession(FakeResponse(200, b"not sqlite")))


def test_install_database_replaces_atomically_and_skips_identical_copy(tmp_path):
    path = tmp_path / "data" / "capital_flow.db"
    content = sqlite_bytes()
    assert install_database(content, path) is True
    assert path.read_bytes() == content
    assert install_database(content, path) is False
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        assert connection.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1
    finally:
        connection.close()


def test_install_database_rejects_invalid_file(tmp_path):
    with pytest.raises(RemoteDatabaseError):
        install_database(b"not a database", tmp_path / "capital_flow.db")