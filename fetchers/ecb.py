"""USDINR from the ECB euro foreign exchange reference rates (series USDINR).

USD/INR = EUR/INR divided by EUR/USD, a derived cross rate (not the RBI/FBIL rate). "N/A" in either
column means missing, so the day is stored as NULL. Days with no ECB row (weekends, TARGET holidays)
are simply absent and are never carried forward. Cite the ECB wherever the series is shown.
"""

from __future__ import annotations

import csv
import io
import zipfile
from typing import Any

from db.normalize import parse_number, to_iso_date
from fetchers.base import (
    FetchContext, Fetcher, Observation, ParseError, ParseResult, Payload, UnrecognisedLayoutError,
)

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
CSV_NAME = "eurofxref-hist.csv"
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
SERIES = "USDINR"


class EcbUsdInrFetcher(Fetcher):
    name = "ECB reference rates (USDINR)"
    series_codes = (SERIES,)

    def fetch(self, http: Any, ctx: FetchContext) -> Payload:
        return Payload(items={"hist": http.get(URL)})

    def parse(self, payload: Payload, ctx: FetchContext) -> ParseResult:
        text = _read_csv_text(payload.items["hist"])
        reader = csv.reader(io.StringIO(text))
        header = next(reader, None)
        if not header:
            raise UnrecognisedLayoutError("file is empty")
        names = [h.strip() for h in header]
        try:
            date_col, usd_col, inr_col = names.index("Date"), names.index("USD"), names.index("INR")
        except ValueError as exc:
            raise UnrecognisedLayoutError("Date, USD or INR column not found") from exc

        since = ctx.since(SERIES).isoformat()
        result = ParseResult()
        for row in reader:
            if not row or not "".join(row).strip():
                continue
            if len(row) <= max(date_col, usd_col, inr_col):
                raise ParseError("a row is shorter than the header")
            try:
                obs_date = to_iso_date(row[date_col])
                if obs_date < since:
                    continue
                usd, inr = parse_number(row[usd_col]), parse_number(row[inr_col])
            except ValueError as exc:
                raise ParseError("a date or rate is not understood") from exc
            if usd is None or inr is None:
                value = None  # "N/A": missing, not zero
            elif usd <= 0 or inr <= 0:
                raise ParseError("a rate is not positive")
            else:
                value = round(inr / usd, 6)
            result.observations.append(Observation(SERIES, obs_date, value, "final", "INR"))
        return result


def _read_csv_text(content: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            try:
                info = archive.getinfo(CSV_NAME)
            except KeyError as exc:
                raise UnrecognisedLayoutError("expected CSV is missing from the archive") from exc
            if info.file_size > MAX_UNCOMPRESSED_BYTES:
                raise ParseError("archive content is larger than expected")
            return archive.read(info).decode("utf-8-sig")
    except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
        raise ParseError("download is not a valid ECB archive") from exc
