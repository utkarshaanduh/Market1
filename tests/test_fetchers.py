"""Parsing, idempotency, failure isolation and missing-value tests for the automatic fetchers.
All inputs are synthetic (see conftest.py) and all HTTP is mocked."""

import json

import pytest

from conftest import FakeHttp, TODAY, frankfurter_json, synthetic_amfi_xlsx, synthetic_ecb_zip
from fetchers import amfi, ecb, frankfurter
from fetchers.amfi import AmfiMonthlyFetcher, candidate_months, parse_month, report_url
from fetchers.base import (
    FetchContext, FetchError, Fetcher, Observation, ParseError, ParseResult, Payload,
    UnrecognisedLayoutError, ValidationError, validate_observations,
)
from fetchers.ecb import EcbUsdInrFetcher
from fetchers.frankfurter import FrankfurterFetcher
from fetchers.run import run_all
from fetchers.store import latest_observation_dates
from fetchers.tables import workbook_rows

CTX = FetchContext(today=TODAY)


def _values(conn, code):
    rows = conn.execute(
        "SELECT o.obs_date, o.value, o.status FROM observation o JOIN series s USING (series_id) "
        "WHERE s.code = ? ORDER BY o.obs_date", (code,)
    ).fetchall()
    return [(r["obs_date"], r["value"], r["status"]) for r in rows]


# --- AMFI ------------------------------------------------------------------------------------

def test_amfi_url():
    assert report_url(2026, 11) == "https://portal.amfiindia.com/spages/amnov2026repo.xls"


def test_amfi_parse_by_label():
    rows = workbook_rows(synthetic_amfi_xlsx())["MCR_MonthlyReport"]
    obs = {o.series_code: o for o in parse_month(rows, 2026, 11)}
    assert obs["MF_NET_FLOW_TOTAL"].value == pytest.approx(-4178.72)
    assert obs["MF_AUM_TOTAL"].value == pytest.approx(8888835.32)
    assert obs["GOLD_ETF_NET_FLOW"].value == pytest.approx(9076.77)
    assert {o.obs_date for o in obs.values()} == {"2026-11-30"}
    assert all(o.status == "final" and o.unit == "INR_CRORE" for o in obs.values())


def test_amfi_rows_located_by_label_not_position():
    rows = workbook_rows(synthetic_amfi_xlsx())["MCR_MonthlyReport"]
    shuffled = [rows[0], rows[1], *reversed(rows[2:])]
    obs = {o.series_code: o.value for o in parse_month(shuffled, 2026, 11)}
    assert obs["GOLD_ETF_NET_FLOW"] == pytest.approx(9076.77)


def test_amfi_wrong_unit_fails_loudly():
    rows = workbook_rows(synthetic_amfi_xlsx(unit="INR in lakh"))["MCR_MonthlyReport"]
    with pytest.raises(UnrecognisedLayoutError):
        parse_month(rows, 2026, 11)


def test_amfi_duplicate_label_fails():
    rows = workbook_rows(synthetic_amfi_xlsx(gold_rows=2))["MCR_MonthlyReport"]
    with pytest.raises(UnrecognisedLayoutError):
        parse_month(rows, 2026, 11)


def test_amfi_wrong_month_rejected():
    rows = workbook_rows(synthetic_amfi_xlsx())["MCR_MonthlyReport"]
    with pytest.raises(ParseError):
        parse_month(rows, 2026, 10)


def test_amfi_missing_figure_is_none_not_zero():
    rows = workbook_rows(synthetic_amfi_xlsx(gold="-"))["MCR_MonthlyReport"]
    obs = {o.series_code: o.value for o in parse_month(rows, 2026, 11)}
    assert obs["GOLD_ETF_NET_FLOW"] is None


def test_amfi_garbage_file_is_parse_error():
    payload = Payload(items={"2026-11": b"<html>not a spreadsheet</html>"})
    with pytest.raises(ParseError):
        AmfiMonthlyFetcher().parse(payload, CTX)


def _stored(*dates):
    return {c: frozenset(dates) for c in AmfiMonthlyFetcher.series_codes}


def test_amfi_candidate_months_skip_stored_and_retry_gaps():
    window = ["2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-31", "2026-11-30"]
    assert candidate_months(FetchContext(today=TODAY, stored_dates=_stored(*window))) == []
    # July failed on an earlier run: it is a gap behind the latest stored month and must be retried.
    gap = [d for d in window if d != "2026-07-31"]
    assert candidate_months(FetchContext(today=TODAY, stored_dates=_stored(*gap))) == [(2026, 7)]
    assert candidate_months(FetchContext(today=TODAY, stored_dates=_stored(*window[:4]))) == [(2026, 10), (2026, 11)]


def test_amfi_month_with_only_some_series_stored_is_retried():
    stored = _stored("2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-31", "2026-11-30")
    stored["GOLD_ETF_NET_FLOW"] = stored["GOLD_ETF_NET_FLOW"] - {"2026-11-30"}
    assert candidate_months(FetchContext(today=TODAY, stored_dates=stored)) == [(2026, 11)]


def test_amfi_sheet_found_by_header_not_name():
    for name in ("MCR", "MCR Monthly Report", "MCR_MonthlyReport"):
        rows = workbook_rows(synthetic_amfi_xlsx())["MCR_MonthlyReport"]
        decoy = [["Sr", "Scheme Name", "Type"]]
        obs = parse_month(amfi.find_report_sheet({name: rows, "NSR": decoy}), 2026, 11)
        assert len(obs) == 3
    with pytest.raises(UnrecognisedLayoutError):
        amfi.find_report_sheet({"NSR": [["Type", "Name of the Schemes"]]})


def test_amfi_scheme_name_column_is_detected_by_header():
    rows = workbook_rows(synthetic_amfi_xlsx())["MCR_MonthlyReport"]
    shifted = [[None, *row] for row in rows]
    obs = {o.series_code: o.value for o in parse_month(shifted, 2026, 11)}
    assert obs["MF_NET_FLOW_TOTAL"] == pytest.approx(-4178.72)
    assert obs["GOLD_ETF_NET_FLOW"] == pytest.approx(9076.77)


def test_amfi_first_run_is_bounded():
    assert len(candidate_months(FetchContext(today=TODAY, backfill_days=3650))) == amfi.MAX_MONTHS_PER_RUN


def test_amfi_unpublished_newest_month_is_not_an_error():
    ctx = FetchContext(today=TODAY, stored_dates=_stored(
        "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-31"))
    http = FakeHttp({"https://portal.amfiindia.com/": None})
    payload = AmfiMonthlyFetcher().fetch(http, ctx)
    assert payload.items == {} and payload.errors == []


# --- ECB -------------------------------------------------------------------------------------

def test_ecb_cross_rate_and_na_is_missing():
    content = synthetic_ecb_zip([
        ("2026-12-11", "1.0820", "100.0040"),
        ("2026-12-10", "N/A", "100.0"),
        ("2026-12-09", "1.0800", "N/A"),
    ])
    result = EcbUsdInrFetcher().parse(Payload(items={"hist": content}), CTX)
    by_date = {o.obs_date: o.value for o in result.observations}
    assert by_date["2026-12-11"] == pytest.approx(100.0040 / 1.0820, rel=1e-6)
    assert by_date["2026-12-10"] is None
    assert by_date["2026-12-09"] is None
    assert all(o.unit == "INR" for o in result.observations)


def test_ecb_missing_columns_fail_loudly():
    content = synthetic_ecb_zip([("2026-12-11", "1.08", "100.0")], header="Date,USD,JPY,GBP,")
    with pytest.raises(UnrecognisedLayoutError):
        EcbUsdInrFetcher().parse(Payload(items={"hist": content}), CTX)


def test_ecb_not_a_zip():
    with pytest.raises(ParseError):
        EcbUsdInrFetcher().parse(Payload(items={"hist": b"nope"}), CTX)


def test_ecb_only_requests_recent_window():
    content = synthetic_ecb_zip([("2020-01-02", "1.1", "80.0"), ("2026-12-11", "1.08", "100.0")])
    obs = EcbUsdInrFetcher().parse(Payload(items={"hist": content}), CTX).observations
    assert [o.obs_date for o in obs] == ["2026-12-11"]


# --- Frankfurter -----------------------------------------------------------------------------

def _frankfurter_http():
    def respond(url, params):
        base = params["base"]
        if base == "XAU":
            # 2026-12-12 and 12-13 are Saturday and Sunday
            return frankfurter_json("XAU", "INR", [("2026-12-11", 346056), ("2026-12-12", 345933),
                                                    ("2026-12-13", 345233), ("2026-12-14", 343183)])
        if base == "XAG":
            return frankfurter_json("XAG", "INR", [("2026-12-11", 5000.5), ("2026-12-13", 5001.5)])
        return frankfurter_json("BTC", "USD", [("2026-12-12", 47567.5), ("2026-12-13", 47662.0)])

    return FakeHttp({frankfurter.URL: respond})


def test_frankfurter_drops_weekends_for_metals_only():
    result = FrankfurterFetcher().run(_frankfurter_http(), CTX)
    by_series = {}
    for o in result.observations:
        by_series.setdefault(o.series_code, []).append(o.obs_date)
    assert by_series["GOLD_SPOT_INR_OZ"] == ["2026-12-11", "2026-12-14"]
    assert by_series["SILVER_SPOT_INR_OZ"] == ["2026-12-11"]
    assert by_series["BTC_USD_PRICE"] == ["2026-12-12", "2026-12-13"]  # weekends kept for BTC


def test_frankfurter_pins_provider_for_btc_and_one_request_per_series():
    http = _frankfurter_http()
    FrankfurterFetcher().run(http, CTX)
    assert len(http.calls) == 3
    params = {p["base"]: p for _, p in http.calls}
    assert params["BTC"]["providers"] == "cm" and "providers" not in params["XAU"]


def test_frankfurter_status_today_provisional():
    obs = FrankfurterFetcher().run(_frankfurter_http(), CTX).observations
    status = {(o.series_code, o.obs_date): o.status for o in obs}
    assert status[("GOLD_SPOT_INR_OZ", "2026-12-14")] == "provisional"
    assert status[("GOLD_SPOT_INR_OZ", "2026-12-11")] == "final"


def test_frankfurter_null_rate_is_missing_not_zero():
    http = FakeHttp({frankfurter.URL: lambda u, p: frankfurter_json(p["base"], p["quotes"], [("2026-12-11", None)])})
    obs = FrankfurterFetcher().run(http, CTX).observations
    assert obs and all(o.value is None for o in obs)


def test_frankfurter_unexpected_shape_fails_loudly():
    with pytest.raises(ParseError):
        FrankfurterFetcher().parse(Payload(items={"BTC_USD_PRICE": json.dumps({"error": "x"}).encode()}), CTX)
    bad_rows = json.dumps([{"date": "2026-12-11", "rate": 1}]).encode()
    with pytest.raises(ParseError):
        FrankfurterFetcher().parse(Payload(items={"BTC_USD_PRICE": bad_rows}), CTX)


def test_frankfurter_one_failed_request_is_partial():
    def respond(url, params):
        if params["base"] == "XAG":
            return FetchError("HTTP 503 after 3 attempts")
        return frankfurter_json(params["base"], params["quotes"], [("2026-12-11", 1.0)])

    result = FrankfurterFetcher().run(FakeHttp({frankfurter.URL: respond}), CTX)
    assert {o.series_code for o in result.observations} == {"GOLD_SPOT_INR_OZ", "BTC_USD_PRICE"}
    assert any("SILVER_SPOT_INR_OZ" in e for e in result.errors)


# --- Validation ------------------------------------------------------------------------------

def test_validate_rejects_bad_observations():
    ok = Observation("USDINR", "2026-12-11", 92.4, "final", "INR")
    validate_observations([ok], ("USDINR",), TODAY)
    for bad in (
        Observation("OTHER", "2026-12-11", 1.0, "final", "INR"),
        Observation("USDINR", "11-12-2026", 1.0, "final", "INR"),
        Observation("USDINR", "2027-06-01", 1.0, "final", "INR"),
        Observation("USDINR", "2026-12-11", float("inf"), "final", "INR"),
        Observation("USDINR", "2026-12-11", 1.0, "draft", "INR"),
        Observation("USDINR", "2026-12-11", 1.0, "final", "ZZZ"),
    ):
        with pytest.raises(ValidationError):
            validate_observations([bad], ("USDINR",), TODAY)
    with pytest.raises(ValidationError):
        validate_observations([ok, ok], ("USDINR",), TODAY)


# --- Runner: storage, idempotency, isolation, fetch_log -------------------------------------

def _all_routes(extra=None):
    routes = {
        amfi.BASE_URL: lambda url, params: synthetic_amfi_xlsx(),
        ecb.URL: synthetic_ecb_zip([("2026-12-11", "1.0820", "100.0040"), ("2026-12-10", "N/A", "100.0")]),
        frankfurter.URL: _frankfurter_http().routes[frankfurter.URL],
    }
    routes.update(extra or {})
    return routes


def test_run_all_writes_everything_with_metadata(conn, tmp_path):
    seed_amfi_october(conn)
    results = run_all(conn, FakeHttp(_all_routes()), today=TODAY, upload_dir=tmp_path)
    assert {r.status for r in results} == {"SUCCESS"}
    assert _values(conn, "MF_NET_FLOW_TOTAL")[-1] == ("2026-11-30", pytest.approx(-4178.72), "final")
    assert _values(conn, "USDINR")[0] == ("2026-12-10", None, "final")  # N/A stays NULL
    row = conn.execute(
        "SELECT o.download_date, o.source, o.unit FROM observation o JOIN series s USING (series_id) "
        "WHERE s.code = 'GOLD_SPOT_INR_OZ' AND o.obs_date = '2026-12-14'"
    ).fetchone()
    assert row["download_date"] == "2026-12-14" and row["unit"] == "INR" and row["source"]
    assert conn.execute("SELECT COUNT(*) FROM observation WHERE value = 0").fetchone()[0] == 0
    log = conn.execute("SELECT source, status, rows_fetched FROM fetch_log").fetchall()
    assert len(log) == 3 and all(r["status"] == "SUCCESS" and r["rows_fetched"] > 0 for r in log)


def seed_amfi_october(conn):
    from db.database import upsert_observation
    from fetchers.store import load_series_index
    index = load_series_index(conn)
    for code in AmfiMonthlyFetcher.series_codes:
        for obs_date in ("2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-31"):
            upsert_observation(conn, series_id=index[code].series_id, obs_date=obs_date, value=1.0,
                               download_date="2026-11-05", status="final", source="seed", unit="INR_CRORE")
    conn.commit()


def test_run_is_idempotent(conn, tmp_path):
    seed_amfi_october(conn)
    run_all(conn, FakeHttp(_all_routes()), today=TODAY, upload_dir=tmp_path)
    count = conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
    snapshot = conn.execute("SELECT series_id, obs_date, value, status FROM observation ORDER BY 1, 2").fetchall()
    second = run_all(conn, FakeHttp(_all_routes()), today=TODAY, upload_dir=tmp_path)
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == count
    assert [tuple(r) for r in conn.execute(
        "SELECT series_id, obs_date, value, status FROM observation ORDER BY 1, 2")] == [tuple(r) for r in snapshot]
    assert all(r.rows_inserted == 0 and r.rows_updated == 0 for r in second)
    assert conn.execute("SELECT COUNT(*) FROM observation_revision").fetchone()[0] == 0


def test_changed_value_is_updated_and_revision_recorded(conn, tmp_path):
    routes = _all_routes()
    run_all(conn, FakeHttp(routes), today=TODAY, upload_dir=tmp_path, only="Frankfurter")
    routes[frankfurter.URL] = lambda url, params: frankfurter_json(
        params["base"], params["quotes"], [("2026-12-11", 111.0)])
    second = run_all(conn, FakeHttp(routes), today=TODAY, upload_dir=tmp_path, only="Frankfurter")
    assert second[0].rows_updated >= 1
    assert conn.execute("SELECT COUNT(*) FROM observation_revision").fetchone()[0] >= 1


def test_one_failing_source_does_not_stop_the_others(conn, tmp_path):
    seed_amfi_october(conn)
    routes = _all_routes({ecb.URL: FetchError("HTTP 503 after 3 attempts")})
    results = {r.source: r for r in run_all(conn, FakeHttp(routes), today=TODAY, upload_dir=tmp_path)}
    assert results[EcbUsdInrFetcher.name].status == "FAILED"
    assert results[AmfiMonthlyFetcher.name].status == "SUCCESS"
    assert results[FrankfurterFetcher.name].status == "SUCCESS"
    assert _values(conn, "USDINR") == []
    assert _values(conn, "BTC_USD_PRICE")
    failed = conn.execute("SELECT status, error_message FROM fetch_log WHERE source = ?",
                          (EcbUsdInrFetcher.name,)).fetchone()
    assert failed["status"] == "FAILED" and "503" in failed["error_message"]


def test_unexpected_exception_is_isolated_and_logged_generically(conn, tmp_path):
    class Exploding(Fetcher):
        name = "Exploding"
        series_codes = ("USDINR",)

        def fetch(self, http, ctx):
            raise RuntimeError("secret-token-123")

        def parse(self, payload, ctx):
            return ParseResult()

    results = run_all(conn, FakeHttp(_all_routes()), fetchers=(Exploding(), EcbUsdInrFetcher()),
                      today=TODAY, upload_dir=tmp_path)
    assert results[0].status == "FAILED" and "secret-token-123" not in results[0].error_message
    assert results[1].status == "SUCCESS"


def test_partial_failure_is_logged_as_partial(conn, tmp_path):
    def respond(url, params):
        if params["base"] == "XAG":
            return FetchError("HTTP 503 after 3 attempts")
        return frankfurter_json(params["base"], params["quotes"], [("2026-12-11", 1.0)])

    results = run_all(conn, FakeHttp({frankfurter.URL: respond}), today=TODAY, upload_dir=tmp_path,
                      only="Frankfurter")
    assert results[0].status == "PARTIAL" and "SILVER_SPOT_INR_OZ" in results[0].error_message
    assert _values(conn, "GOLD_SPOT_INR_OZ")


def test_unit_mismatch_stores_nothing(conn, tmp_path):
    class WrongUnit(Fetcher):
        name = "WrongUnit"
        series_codes = ("USDINR",)

        def fetch(self, http, ctx):
            return Payload()

        def parse(self, payload, ctx):
            return ParseResult([Observation("USDINR", "2026-12-11", 1.0, "final", "USD")])

    results = run_all(conn, FakeHttp({}), fetchers=(WrongUnit(),), today=TODAY, upload_dir=tmp_path)
    assert results[0].status == "FAILED"
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 0


def test_non_automated_series_fetcher_is_skipped(conn, tmp_path):
    class ManualSeries(Fetcher):
        name = "ManualSeries"
        series_codes = ("EQ_FII_NET_NSE",)

        def fetch(self, http, ctx):
            raise AssertionError("must not run")

        def parse(self, payload, ctx):
            raise AssertionError("must not run")

    results = run_all(conn, FakeHttp({}), fetchers=(ManualSeries(),), today=TODAY, upload_dir=tmp_path)
    assert results[0].status == "SKIPPED"
    assert conn.execute("SELECT status FROM fetch_log").fetchone()["status"] == "SKIPPED"


def test_latest_observation_dates(conn, tmp_path):
    run_all(conn, FakeHttp(_all_routes()), today=TODAY, upload_dir=tmp_path, only="ECB")
    assert latest_observation_dates(conn)["USDINR"] == "2026-12-11"
