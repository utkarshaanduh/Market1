"""Network policy: live data sources may be contacted only from a GitHub-hosted Actions runner.

Firm rule: this project must not call the ECB, Frankfurter/Coin Metrics or AMFI endpoints from a
local device. All network access goes through fetchers.http.HttpClient, which calls require_network()
before every request. There is deliberately no override setting.

This is a guard against accidental use, not a defence against someone who edits the code or fakes
the environment variables. GITHUB_ACTIONS alone is not enough: a self-hosted runner on a personal
device also sets it, so RUNNER_ENVIRONMENT must say "github-hosted".
"""

from __future__ import annotations

import os

from fetchers.base import FetchError

BLOCKED_MESSAGE = (
    "network access is disabled on this device; data sources are contacted only by the "
    "GitHub-hosted Actions workflow"
)


class NetworkBlockedError(FetchError):
    """Raised instead of making a request when the environment is not a GitHub-hosted runner."""


def network_allowed() -> bool:
    return (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    )


def require_network() -> None:
    if not network_allowed():
        raise NetworkBlockedError(BLOCKED_MESSAGE)
