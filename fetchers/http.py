"""HTTP access for fetchers: HTTPS only, timeouts, bounded retries with backoff, a descriptive
User-Agent, a minimum gap between requests, and a cap on download size.

Error messages are written to fetch_log, so they carry only the status code or exception class.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

import requests

from fetchers.base import FetchError
from fetchers.guard import require_network

logger = logging.getLogger(__name__)

USER_AGENT = "CapitalFlowMonitor/0.1 (personal, non-commercial research tool)"
DEFAULT_TIMEOUT = (10.0, 30.0)  # connect, read (seconds)
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 2.0
DEFAULT_MIN_INTERVAL = 1.0
DEFAULT_MAX_BYTES = 25 * 1024 * 1024
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class HttpClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        *,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        max_bytes: int = DEFAULT_MAX_BYTES,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})
        self._timeout = timeout
        self._max_attempts = max(1, max_attempts)
        self._backoff = backoff_seconds
        self._min_interval = min_interval
        self._max_bytes = max_bytes
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def get(
        self, url: str, params: Mapping[str, str] | None = None, *, allow_404: bool = False
    ) -> bytes | None:
        """GET ``url`` and return the body. Returns None for a 404 only when ``allow_404`` is True."""
        require_network()  # first: nothing else runs, and no request is made, off a GitHub-hosted runner
        _require_https(url)
        last_problem = "request failed"
        for attempt in range(1, self._max_attempts + 1):
            if attempt > 1:
                self._sleep(self._backoff * 2 ** (attempt - 2))
            self._respect_interval()
            try:
                response = self._session.get(
                    url, params=params, timeout=self._timeout, stream=True, allow_redirects=True
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_problem = type(exc).__name__
                logger.warning("http attempt failed host=%s attempt=%d error=%s",
                               urlparse(url).hostname, attempt, last_problem)
                continue
            except requests.RequestException as exc:
                raise FetchError(f"request failed: {type(exc).__name__}") from exc
            try:
                for hop in (*response.history, response):
                    _require_https(hop.url)
                status = response.status_code
                if status == 404 and allow_404:
                    return None
                if status in _RETRY_STATUS:
                    last_problem = f"HTTP {status}"
                    logger.warning("http attempt failed host=%s attempt=%d status=%d",
                                   urlparse(url).hostname, attempt, status)
                    continue
                if status != 200:
                    raise FetchError(f"HTTP {status}")
                return self._read_body(response)
            finally:
                response.close()
        raise FetchError(f"{last_problem} after {self._max_attempts} attempts")

    def _read_body(self, response: requests.Response) -> bytes:
        chunks: list[bytes] = []
        total = 0
        try:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                total += len(chunk)
                if total > self._max_bytes:
                    raise FetchError("response larger than the allowed size")
                chunks.append(chunk)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise FetchError(f"download interrupted: {type(exc).__name__}") from exc
        return b"".join(chunks)

    def _respect_interval(self) -> None:
        now = self._clock()
        if self._last_request is not None:
            wait = self._min_interval - (now - self._last_request)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_request = now


def _require_https(url: Any) -> None:
    if urlparse(str(url)).scheme != "https":
        raise FetchError("only https URLs are allowed")
