"""The network guard: no request leaves this device unless the process is on a GitHub-hosted runner.
No network is used; a fake session records whether a request was attempted."""

import pytest

from fetchers import run as run_module
from fetchers.guard import NetworkBlockedError, network_allowed, require_network
from fetchers.base import FetchError
from fetchers.http import HttpClient


class RecordingSession:
    def __init__(self):
        self.headers = {}
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        raise AssertionError("a request was attempted while the guard should have blocked it")


@pytest.fixture()
def clean_env(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("RUNNER_ENVIRONMENT", raising=False)
    return monkeypatch


def test_blocked_by_default(clean_env):
    assert network_allowed() is False
    with pytest.raises(NetworkBlockedError):
        require_network()


def test_blocked_error_is_a_fetch_error(clean_env):
    # so existing failure isolation treats it like any other fetch failure
    assert issubclass(NetworkBlockedError, FetchError)


@pytest.mark.parametrize("env", [
    {"GITHUB_ACTIONS": "true"},                                              # no runner type
    {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "self-hosted"},         # self-hosted runner on a device
    {"RUNNER_ENVIRONMENT": "github-hosted"},                                 # missing GITHUB_ACTIONS
    {"GITHUB_ACTIONS": "false", "RUNNER_ENVIRONMENT": "github-hosted"},
    {"GITHUB_ACTIONS": "True", "RUNNER_ENVIRONMENT": "github-hosted"},       # exact match only
    {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "GitHub-Hosted"},
])
def test_only_a_github_hosted_runner_is_allowed(clean_env, env):
    for key, value in env.items():
        clean_env.setenv(key, value)
    assert network_allowed() is False


def test_allowed_on_github_hosted_runner(clean_env):
    clean_env.setenv("GITHUB_ACTIONS", "true")
    clean_env.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    assert network_allowed() is True
    require_network()  # does not raise


def test_http_client_makes_no_request_when_blocked(clean_env):
    session = RecordingSession()
    client = HttpClient(session, sleep=lambda s: None, clock=lambda: 0.0)
    with pytest.raises(NetworkBlockedError):
        client.get("https://api.frankfurter.dev/v2/rates")
    assert session.calls == []


def test_blocked_even_when_the_url_is_invalid(clean_env):
    session = RecordingSession()
    client = HttpClient(session, sleep=lambda s: None, clock=lambda: 0.0)
    with pytest.raises(NetworkBlockedError):
        client.get("http://example.org/x")
    assert session.calls == []


def test_runner_command_off_runner_runs_no_fetcher(clean_env, tmp_path, capsys, monkeypatch):
    """python -m fetchers.run on this device: no fetcher is run, nothing is logged as FAILED, exit 0."""
    seen = []
    monkeypatch.setattr(run_module, "run_all", lambda conn, http, **kw: seen.append(kw["fetchers"]) or [])
    code = run_module.main(["--db", str(tmp_path / "t.db"), "--no-uploads"])
    out = capsys.readouterr().out
    assert code == 0
    assert seen == [()]
    assert "disabled on this device" in out


def test_runner_command_on_runner_uses_the_automatic_fetchers(clean_env, tmp_path, monkeypatch):
    clean_env.setenv("GITHUB_ACTIONS", "true")
    clean_env.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    seen = []
    monkeypatch.setattr(run_module, "run_all", lambda conn, http, **kw: seen.append(kw["fetchers"]) or [])
    run_module.main(["--db", str(tmp_path / "t.db"), "--no-uploads"])
    assert seen == [run_module.AUTOMATIC_FETCHERS]
