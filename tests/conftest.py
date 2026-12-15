"""Shared test helpers. Everything here is SYNTHETIC: invented numbers in the same shape as the real
sources, used only so tests never touch the network."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date

import pytest
import xlsxwriter

from db.database import init_db
from db.registry import load_registry, sync_registry
from fetchers.base import FetchError
from fetchers.store import load_series_index

TODAY = date(2026, 12, 14)


class FakeHttp:
    """Stands in for fetchers.http.HttpClient. ``routes`` maps a URL prefix to bytes, None (404) or an exception."""

    def __init__(self, routes):
        self.routes = routes
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url, params=None, *, allow_404=False):
        self.calls.append((url, dict(params) if params else None))
        for prefix, response in self.routes.items():
            if url.startswith(prefix):
                if callable(response):
                    response = response(url, params)
                if isinstance(response, Exception):
                    raise response
                if response is None:
                    if allow_404:
                        return None
                    raise FetchError("HTTP 404")
                return response
        raise FetchError("HTTP 404")


@pytest.fixture()
def conn():
    c = init_db(":memory:")
    sync_registry(c, load_registry())
    yield c
    c.close()


@pytest.fixture()
def index(conn):
    return load_series_index(conn)


def synthetic_amfi_xlsx(year=2026, month=11, *, gold_rows=1, unit="INR in crore", net=-4178.72,
                        aum=8888835.32, gold=9076.77, month_name="November", day=30) -> bytes:
    """SYNTHETIC workbook shaped like the AMFI monthly sheet (xlsx instead of xls; same reader)."""
    buffer = io.BytesIO()
    wb = xlsxwriter.Workbook(buffer, {"in_memory": True})
    ws = wb.add_worksheet("MCR_MonthlyReport")
    ws.write_row(0, 0, [f"Monthly Report for the month of {month_name} -{year} "])
    ws.write_row(1, 0, [
        "Sr ", "Scheme Name ", f"No. of Schemes as on {month_name} {day}, {year}", "No. of Folios",
        f"Funds Mobilized for the month of {month_name} {year} ({unit})",
        f"Repurchase/Redemption for the month of {month_name} {year} ({unit})",
        f"Net Inflow (+ve)/Outflow (-ve) for the month of {month_name} {year} ({unit})",
        f"Net Assets Under Management as on {month_name} {day}, {year} ({unit})",
    ])
    ws.write_row(2, 0, ["I", "Debt Schemes", "", "", "", "", "", ""])
    ws.write_row(3, 0, ["i", "Liquid Fund", 44, 100, 5.0, 4.0, 1.0, 2.0])
    ws.write_row(4, 0, ["VII", "Exchange Traded Funds (ETFs)", "", "", "", "", "", ""])
    row = 5
    for _ in range(gold_rows):
        ws.write_row(row, 0, ["iv", "Gold ETF", 26, 100, 10.0, 1.0, gold, 169192.5])
        row += 1
    ws.write_row(row, 0, ["v", "Silver ETF", 20, 100, 11.0, 2.0, 9278.28, 67353.6])
    ws.write_row(row + 1, 0, ["", "Grand Total ", 2028, 100, 1.0, 1.0, net, aum])
    wb.close()
    return buffer.getvalue()


def synthetic_ecb_zip(rows: list[tuple[str, str, str]], header="Date,USD,JPY,INR,") -> bytes:
    """SYNTHETIC eurofxref-hist.zip. Each row is (date, USD, INR); JPY is filler."""
    lines = [header] + [f"{d},{usd},170.0,{inr}," for d, usd, inr in rows]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("eurofxref-hist.csv", "\n".join(lines) + "\n")
    return buffer.getvalue()


def frankfurter_json(base, quote, rows: list[tuple[str, float | None]]) -> bytes:
    return json.dumps(
        [{"date": d, "base": base, "quote": quote, "rate": r} for d, r in rows]
    ).encode()
