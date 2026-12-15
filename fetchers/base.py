"""Common fetcher interface: fetch -> parse -> validate -> observations.

A fetcher only knows how to get and understand one source. It never touches the database; the
runner (fetchers/run.py) writes the observations and the fetch_log. Messages in the exceptions
defined here are written to fetch_log, so they must be generic and never contain secrets.
"""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Mapping

from db.normalize import KNOWN_UNITS

VALID_STATUSES = frozenset({"provisional", "final"})
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class FetchError(Exception):
    """A source could not be fetched or understood. The message is safe to store in fetch_log."""


class ParseError(FetchError):
    """The downloaded content did not have the expected structure."""


class UnrecognisedLayoutError(ParseError):
    """A file has columns or units that the parser does not know. Never guessed around."""


class ValidationError(FetchError):
    """A parsed observation failed a sanity check."""


@dataclass(frozen=True)
class Observation:
    """One value for one series on one date. ``value`` None means missing (stored as NULL, never 0)."""

    series_code: str
    obs_date: str  # YYYY-MM-DD
    value: float | None
    status: str  # 'provisional' | 'final'
    unit: str  # must equal the registry unit; the runner checks it


@dataclass
class FetchContext:
    """What a fetcher may know about the database, passed in so fetchers stay DB-free."""

    today: date
    latest_obs: Mapping[str, str] = field(default_factory=dict)  # series code -> latest obs_date
    stored_dates: Mapping[str, frozenset[str]] = field(default_factory=dict)  # series code -> all obs_dates
    backfill_days: int = 365

    def since(self, series_code: str, overlap_days: int = 7) -> date:
        """First date to request: a short overlap before the latest stored date, else the backfill window."""
        latest = self.latest_obs.get(series_code)
        if latest:
            return date.fromisoformat(latest) - timedelta(days=overlap_days)
        return self.today - timedelta(days=self.backfill_days)


@dataclass
class Payload:
    """Raw downloaded content keyed by a fetcher-defined label, plus non-fatal fetch problems."""

    items: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    observations: list[Observation] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class FetchResult:
    observations: list[Observation]
    errors: list[str]


class Fetcher(ABC):
    """Interface every automatic fetcher implements."""

    name: str = ""
    series_codes: tuple[str, ...] = ()

    @abstractmethod
    def fetch(self, http: Any, ctx: FetchContext) -> Payload:
        """Download raw content. Raise FetchError for a total failure; put partial problems in Payload.errors."""

    @abstractmethod
    def parse(self, payload: Payload, ctx: FetchContext) -> ParseResult:
        """Turn raw content into observations in registry units. Raise ParseError on unknown layouts."""

    def validate(self, observations: list[Observation], ctx: FetchContext) -> None:
        """Sanity checks common to all fetchers. Raises ValidationError on the first problem."""
        validate_observations(observations, self.series_codes, ctx.today)

    def run(self, http: Any, ctx: FetchContext) -> FetchResult:
        payload = self.fetch(http, ctx)
        parsed = self.parse(payload, ctx)
        self.validate(parsed.observations, ctx)
        return FetchResult(parsed.observations, [*payload.errors, *parsed.errors])


def validate_observations(
    observations: list[Observation], allowed_series: tuple[str, ...], today: date
) -> None:
    seen: set[tuple[str, str]] = set()
    latest_allowed = today + timedelta(days=1)  # tolerate timezone differences, nothing further
    for obs in observations:
        if obs.series_code not in allowed_series:
            raise ValidationError("observation for a series this source does not provide")
        if not _ISO_DATE.fullmatch(obs.obs_date):
            raise ValidationError("observation date is not ISO 8601")
        try:
            obs_day = date.fromisoformat(obs.obs_date)
        except ValueError as exc:
            raise ValidationError("observation date is not a real date") from exc
        if obs_day > latest_allowed:
            raise ValidationError("observation date is in the future")
        if obs.value is not None and (isinstance(obs.value, bool) or not math.isfinite(obs.value)):
            raise ValidationError("observation value is not a finite number")
        if obs.status not in VALID_STATUSES:
            raise ValidationError("observation status must be provisional or final")
        if obs.unit not in KNOWN_UNITS:
            raise ValidationError("observation unit is unknown")
        key = (obs.series_code, obs.obs_date)
        if key in seen:
            raise ValidationError("duplicate observation for one series and date")
        seen.add(key)
