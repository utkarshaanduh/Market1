"""Tests for dashboard/export.py. The workbook is read back (python-calamine via pandas, no openpyxl) and
compared with the database. All data is SYNTHETIC."""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from dashboard import data as dd
from dashboard.export import (
    HISTORY_COLUMNS, HISTORY_SHEET, METADATA_COLUMNS, METADATA_SHEET, build_frames, export_workbook, neutralise,
)
from dashboard.indicators import DomainMeta, SeriesMeta
from db.database import upsert_observation

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def put(conn, code, obs_date, value, status="final"):
    row = conn.execute("SELECT series_id, unit, source FROM series WHERE code = ?", (code,)).fetchone()
    upsert_observation(
        conn, series_id=row["series_id"], obs_date=obs_date, value=value, download_date="2026-12-14",
        status=status, source=row["source"], unit=row["unit"],
    )
    conn.commit()


@pytest.fixture()
def filled(conn):
    put(conn, "USDINR", "2026-12-09", 91.5)
    put(conn, "USDINR", "2026-12-10", None)  # missing, must stay blank
    put(conn, "USDINR", "2026-12-11", 92.425)
    put(conn, "MF_NET_FLOW_TOTAL", "2026-10-31", -9000.5)
    put(conn, "MF_NET_FLOW_TOTAL", "2026-11-30", -4178.72)
    put(conn, "GOLD_SPOT_INR_OZ", "2026-12-14", 343183.0, "provisional")
    return conn


def read(xlsx: bytes, sheet: str) -> pd.DataFrame:
    return pd.read_excel(io.BytesIO(xlsx), sheet_name=sheet, engine="calamine")


def test_workbook_has_two_sheets_and_columns(filled):
    xlsx = export_workbook(filled, now=NOW)
    assert pd.ExcelFile(io.BytesIO(xlsx), engine="calamine").sheet_names == [HISTORY_SHEET, METADATA_SHEET]
    assert list(read(xlsx, HISTORY_SHEET).columns) == HISTORY_COLUMNS
    assert list(read(xlsx, METADATA_SHEET).columns) == METADATA_COLUMNS


def test_values_match_database_and_missing_stays_blank(filled):
    hist = read(export_workbook(filled, now=NOW), HISTORY_SHEET)
    assert len(hist) == 6  # every stored row, including the NULL one
    db = {
        (r["code"], r["obs_date"]): r["value"]
        for r in filled.execute(
            "SELECT s.code, o.obs_date, o.value FROM observation o JOIN series s USING (series_id)"
        )
    }
    for _, row in hist.iterrows():
        key = (row["series_code"], pd.Timestamp(row["date"]).strftime("%Y-%m-%d"))
        expected = db[key]
        if expected is None:
            assert pd.isna(row["value"])
        else:
            assert row["value"] == pytest.approx(expected)
    blank = hist[(hist["series_code"] == "USDINR") & (pd.to_datetime(hist["date"]) == "2026-12-10")]
    assert len(blank) == 1 and pd.isna(blank.iloc[0]["value"])
    assert not (hist["value"] == 0).any()  # missing is never written as 0


def test_blank_cell_is_absent_in_the_file(filled):
    xlsx = export_workbook(filled, domain_codes=["CURRENCY_FX"], now=NOW)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as zf:
        sheet = zf.read("xl/worksheets/sheet1.xml").decode()
    # 3 data rows + header; the value column (D) has only 2 numeric cells, none holding 0
    assert sheet.count('r="D2"') + sheet.count('r="D3"') + sheet.count('r="D4"') == 2
    assert 'r="D3"' not in sheet  # the missing 2026-12-10 value has no cell at all
    assert not re.search(r'<c r="D\d+"[^>]*><v>0</v>', sheet)  # and no numeric cell holds 0


def test_history_row_content_and_units(filled):
    hist = read(export_workbook(filled, now=NOW), HISTORY_SHEET)
    gold = hist[hist["series_code"] == "GOLD_SPOT_INR_OZ"].iloc[0]
    assert gold["domain"] == "Gold and silver" and gold["metric_type"] == "PRICE"
    assert gold["status"] == "provisional" and gold["unit"] == "INR" and gold["value"] == 343183.0
    assert pd.Timestamp(gold["download_date"]) == pd.Timestamp("2026-12-14")
    assert "Frankfurter" in gold["source"]


def test_domain_filter(filled):
    hist = read(export_workbook(filled, domain_codes=["MUTUAL_FUNDS"], now=NOW), HISTORY_SHEET)
    assert set(hist["series_code"]) == {"MF_NET_FLOW_TOTAL"} and len(hist) == 2
    meta = read(export_workbook(filled, domain_codes=["MUTUAL_FUNDS"], now=NOW), METADATA_SHEET)
    assert set(meta["domain"]) == {"Mutual funds"} and len(meta) == 3
    none = read(export_workbook(filled, domain_codes=[], now=NOW), HISTORY_SHEET)
    assert none.empty and list(none.columns) == HISTORY_COLUMNS


def test_date_range_filter_is_inclusive(filled):
    hist = read(export_workbook(filled, start="2026-12-10", end="2026-12-11", now=NOW), HISTORY_SHEET)
    assert set(pd.to_datetime(hist["date"]).dt.strftime("%Y-%m-%d")) == {"2026-12-10", "2026-12-11"}
    only_start = read(export_workbook(filled, start="2026-12-14", now=NOW), HISTORY_SHEET)
    assert list(only_start["series_code"]) == ["GOLD_SPOT_INR_OZ"]
    only_end = read(export_workbook(filled, end="2026-10-31", now=NOW), HISTORY_SHEET)
    assert list(only_end["series_code"]) == ["MF_NET_FLOW_TOTAL"]


def test_bad_dates_are_rejected(filled):
    with pytest.raises(ValueError):
        export_workbook(filled, start="14/12/2026", now=NOW)
    with pytest.raises(ValueError):
        export_workbook(filled, start="2026-12-11", end="2026-12-01", now=NOW)


def test_metadata_sheet(filled):
    meta = read(export_workbook(filled, now=NOW), METADATA_SHEET).set_index("series_code")
    assert len(meta) == 23  # series with no data are listed too
    assert meta.loc["USDINR", "observations_exported"] == 3
    assert meta.loc["EQ_FII_NET_NSE", "observations_exported"] == 0
    assert "European Central Bank" in meta.loc["USDINR", "terms_attribution"]
    assert "CC BY-NC 4.0" in meta.loc["BTC_USD_PRICE", "terms_attribution"]
    assert "NOT the Indian domestic" in meta.loc["GOLD_SPOT_INR_OZ", "terms_attribution"]
    assert meta.loc["USDINR", "verified"] == "Yes" and meta.loc["EQ_FII_NET_NSE", "verified"] == "No"
    assert meta.loc["USDINR", "export_timestamp_utc"] == "2026-12-14T12:00:00Z"
    assert meta.loc["MF_NET_FLOW_TOTAL", "frequency"] == "MONTHLY"
    assert meta.loc["MF_NET_FLOW_TOTAL", "metric_type"] == "FLOW" and meta.loc["MF_NET_FLOW_TOTAL", "coverage"] == "High"


def test_quality_status_is_exported_from_full_history(filled):
    put(filled, "GOLD_SPOT_INR_OZ", "2026-12-13", 200000.0)
    hist = read(export_workbook(filled, start="2026-12-14", now=NOW), HISTORY_SHEET)
    gold = hist[hist["series_code"] == "GOLD_SPOT_INR_OZ"].iloc[0]
    assert gold["quality_status"] == "SUSPECT"

    meta = read(export_workbook(filled, now=NOW), METADATA_SHEET).set_index("series_code")
    assert meta.loc["GOLD_SPOT_INR_OZ", "quality_status"] == "SUSPECT"
    assert "moved more than" in meta.loc["GOLD_SPOT_INR_OZ", "quality_reasons"]
    assert meta.loc["EQ_FII_NET_NSE", "quality_status"] == "MISSING"


def test_overlapping_nse_and_nsdl_flows_stay_separate_in_export(conn):
    put(conn, "EQ_FII_NET_NSE", "2026-12-10", 100.0)
    put(conn, "EQ_FPI_NET_NSDL", "2026-12-10", 300.0)
    history = read(
        export_workbook(conn, domain_codes=["LISTED_EQUITIES"], now=NOW), HISTORY_SHEET
    ).set_index("series_code")
    assert history.loc["EQ_FII_NET_NSE", "value"] == 100.0
    assert history.loc["EQ_FPI_NET_NSDL", "value"] == 300.0
    assert len(history) == 2


def test_empty_and_missing_database_still_export():
    xlsx = export_workbook(None, now=NOW)
    assert read(xlsx, HISTORY_SHEET).empty
    assert len(read(xlsx, METADATA_SHEET)) == 23


def test_real_shaped_db_without_tables(tmp_path):
    import sqlite3

    path = tmp_path / "bare.db"
    sqlite3.connect(path).close()
    conn = dd.open_readonly(path)
    assert read(export_workbook(conn, now=NOW), HISTORY_SHEET).empty
    conn.close()


# --- formula injection --------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=1", "\r=1"])
def test_neutralise_prefixes_dangerous_text(text):
    assert neutralise(text) == "'" + text


def test_neutralise_leaves_safe_values_alone():
    assert neutralise("Mutual funds") == "Mutual funds"
    assert neutralise("") == ""
    assert neutralise(-5.0) == -5.0 and neutralise(None) is None


def test_hostile_text_in_metadata_never_becomes_a_formula(filled):
    domain = DomainMeta("D", "=HYPERLINK(\"http://evil\")", 1, "Low")
    series = SeriesMeta(
        code="@EVIL", name="+cmd|' /C calc'!A0", domain_code="D", frequency="DAILY", metric_type="PRICE",
        unit="INR", source="-1+1", coverage="Low", notes="=1+1", url="@x", verified=True,
    )
    xlsx = export_workbook(filled, now=NOW, metadata=([domain], [series]))
    meta = read(xlsx, METADATA_SHEET).iloc[0]
    assert meta["series_code"] == "'@EVIL" and meta["series_name"].startswith("'+cmd")
    assert meta["domain"].startswith("'=") and meta["source"] == "'-1+1" and meta["notes"] == "'=1+1"
    with zipfile.ZipFile(io.BytesIO(xlsx)) as zf:
        for name in zf.namelist():
            if name.startswith("xl/worksheets/"):
                assert "<f>" not in zf.read(name).decode()  # no formula cell anywhere


def test_hostile_text_in_history_is_neutralised(conn):
    row = conn.execute("SELECT series_id, unit FROM series WHERE code = 'USDINR'").fetchone()
    upsert_observation(conn, series_id=row["series_id"], obs_date="2026-12-11", value=1.0,
                       download_date="2026-12-14", status="final", source="=BAD()", unit=row["unit"])
    conn.commit()
    hist, _ = build_frames(conn, now=NOW)
    assert hist.iloc[0]["source"] == "'=BAD()"
    xlsx = export_workbook(conn, now=NOW)
    assert read(xlsx, HISTORY_SHEET).iloc[0]["source"] == "'=BAD()"
    with zipfile.ZipFile(io.BytesIO(xlsx)) as zf:
        assert "<f>" not in zf.read("xl/worksheets/sheet1.xml").decode()


def test_no_openpyxl_import():
    import dashboard.export as mod

    source = Path(mod.__file__).read_text(encoding="utf-8")
    assert "import openpyxl" not in source and "from openpyxl" not in source and 'engine="openpyxl"' not in source
