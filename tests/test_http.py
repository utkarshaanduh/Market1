"""HTTP client behaviour with a fake session: HTTPS only, retries with backoff, 404 handling, size cap,
User-Agent. No network."""

import pytest
import requests

from fetchers.base import FetchError
from fetchers.http import USER_AGENT, HttpClient


class FakeResponse:
    def __init__(self, status=200, body=b"ok", history=(), url="https://example.org/x"):
        self.status_code = status
        self._body = body
        self.history = list(history)
        self.url = url
        self.closed = False

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, outcomes):
        self.headers = {}
        self.outcomes = list(outcomes)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture(autouse=True)
def _pretend_github_hosted_runner(monkeypatch):
    """These tests use a fake session (no network); they exercise HttpClient as it behaves on a runner."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")


def _client(outcomes, **kwargs):
    sleeps = []
    session = FakeSession(outcomes)
    client = HttpClient(session, sleep=sleeps.append, clock=lambda: 0.0, **kwargs)
    return client, session, sleeps


def test_user_agent_and_timeout_are_set():
    client, session, _ = _client([FakeResponse()])
    assert client.get("https://example.org/x") == b"ok"
    assert session.headers["User-Agent"] == USER_AGENT and "CapitalFlowMonitor" in USER_AGENT
    assert session.calls[0][1]["timeout"] == (10.0, 30.0)


def test_http_url_is_refused_without_a_request():
    client, session, _ = _client([])
    with pytest.raises(FetchError):
        client.get("http://example.org/x")
    assert session.calls == []


def test_redirect_to_http_is_refused():
    downgraded = FakeResponse(history=[FakeResponse(301, url="http://example.org/y")])
    client, _, _ = _client([downgraded])
    with pytest.raises(FetchError):
        client.get("https://example.org/x")


def test_retries_with_exponential_backoff_then_succeeds():
    client, session, sleeps = _client(
        [FakeResponse(503), requests.ConnectionError("boom"), FakeResponse(200, b"done")],
        backoff_seconds=2.0, min_interval=0.0,
    )
    assert client.get("https://example.org/x") == b"done"
    assert len(session.calls) == 3
    assert [s for s in sleeps if s > 0] == [2.0, 4.0]


def test_retries_are_bounded_and_message_is_generic():
    client, session, _ = _client([FakeResponse(503)] * 3)
    with pytest.raises(FetchError) as excinfo:
        client.get("https://example.org/x?token=abc")
    assert len(session.calls) == 3
    assert "503" in str(excinfo.value) and "token" not in str(excinfo.value)


def test_client_error_is_not_retried():
    client, session, _ = _client([FakeResponse(403)])
    with pytest.raises(FetchError, match="403"):
        client.get("https://example.org/x")
    assert len(session.calls) == 1


def test_404_allowed_returns_none():
    client, _, _ = _client([FakeResponse(404)])
    assert client.get("https://example.org/x", allow_404=True) is None


def test_oversized_body_is_refused():
    client, _, _ = _client([FakeResponse(200, b"x" * 100)], max_bytes=10)
    with pytest.raises(FetchError):
        client.get("https://example.org/x")


def test_minimum_interval_between_requests():
    ticks = iter([0.0, 0.2, 5.0])  # first request, second request (too soon), clock after sleeping
    sleeps = []
    session = FakeSession([FakeResponse(), FakeResponse()])
    client = HttpClient(session, sleep=sleeps.append, clock=lambda: next(ticks), min_interval=1.0)
    client.get("https://example.org/a")
    client.get("https://example.org/b")
    assert sleeps and sleeps[0] == pytest.approx(0.8)
