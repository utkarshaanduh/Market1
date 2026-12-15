"""Gold, silver and Bitcoin from the Frankfurter API (GOLD_SPOT_INR_OZ, SILVER_SPOT_INR_OZ, BTC_USD_PRICE).

Frankfurter publishes no terms or rate limit, so this makes exactly one request per series per run and
treats failures as best effort. Metals are international spot (INR per troy ounce): Saturday and Sunday
rows are carried-forward values and are dropped. Bitcoin is pinned to providers=cm (Coin Metrics,
CC BY-NC 4.0: attribute, non-commercial) and includes weekends. A row dated today is provisional.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from db.normalize import parse_number, to_iso_date
from fetchers.base import (
    FetchContext, FetchError, Fetcher, Observation, ParseError, ParseResult, Payload,
)

URL = "https://api.frankfurter.dev/v2/rates"


@dataclass(frozen=True)
class _Spec:
    series_code: str
    base: str
    quote: str
    unit: str
    providers: str | None
    weekdays_only: bool


SPECS = (
    _Spec("GOLD_SPOT_INR_OZ", "XAU", "INR", "INR", None, True),
    _Spec("SILVER_SPOT_INR_OZ", "XAG", "INR", "INR", None, True),
    _Spec("BTC_USD_PRICE", "BTC", "USD", "USD", "cm", False),
)


class FrankfurterFetcher(Fetcher):
    name = "Frankfurter API (gold, silver, BTC)"
    series_codes = tuple(s.series_code for s in SPECS)

    def fetch(self, http: Any, ctx: FetchContext) -> Payload:
        payload = Payload()
        for spec in SPECS:
            params = {
                "base": spec.base,
                "quotes": spec.quote,
                "from": ctx.since(spec.series_code).isoformat(),
                "to": ctx.today.isoformat(),
            }
            if spec.providers:
                params["providers"] = spec.providers
            try:
                payload.items[spec.series_code] = http.get(URL, params=params)
            except FetchError as exc:
                payload.errors.append(f"{spec.series_code}: {exc}")
        if not payload.items:
            raise FetchError("; ".join(payload.errors))
        return payload

    def parse(self, payload: Payload, ctx: FetchContext) -> ParseResult:
        result = ParseResult()
        for spec in SPECS:
            content = payload.items.get(spec.series_code)
            if content is None:
                continue  # the failed download is already in payload.errors
            try:
                result.observations.extend(_parse_series(spec, content, ctx.today))
            except ParseError as exc:
                result.errors.append(f"{spec.series_code}: {exc}")
        if not result.observations and result.errors:
            raise ParseError("; ".join(result.errors))
        return result


def _parse_series(spec: _Spec, content: bytes, today: date) -> list[Observation]:
    try:
        rows = json.loads(content)
    except ValueError as exc:
        raise ParseError("response is not valid JSON") from exc
    if not isinstance(rows, list):
        raise ParseError("response is not a list of rates")

    observations: list[Observation] = []
    for row in rows:
        if not isinstance(row, dict) or {"date", "base", "quote", "rate"} - row.keys():
            raise ParseError("a rate row has unexpected fields")
        if row["base"] != spec.base or row["quote"] != spec.quote:
            raise ParseError("response currencies are not the ones requested")
        try:
            obs_date = to_iso_date(row["date"])
            rate = parse_number(row["rate"])
        except ValueError as exc:
            raise ParseError("a date or rate is not understood") from exc
        if spec.weekdays_only and date.fromisoformat(obs_date).weekday() >= 5:
            continue  # carried-forward weekend value
        if rate is not None and rate <= 0:
            raise ParseError("a rate is not positive")
        status = "provisional" if obs_date >= today.isoformat() else "final"
        observations.append(Observation(spec.series_code, obs_date, rate, status, spec.unit))
    return observations
