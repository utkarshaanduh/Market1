"""Tests for dashboard/data.py and dashboard/display.py (data loading and formatting, not rendering).
All data is SYNTHETIC."""

from __future__ import annotations

import sqlite3
from datetime import date

from dashboard import data as dd
from dashboard.display import escape_md, format_pct, format_value, series_table, summary_table
from dashboard.indicators import Direction, build_domain_rows, compute_indicator
from db.database import init_db, upsert_observation
from db.quality import QualityReport

TODAY = date(2026, 12, 14)


def put(conn, code, obs_date, value, status="final"):
    row = conn.execute("SELECT series_id, unit, source FROM series WHERE code = ?", (code,)).fetchone()
    upsert_observation(
        conn, series_id=row["series_id"], obs_date=obs_date, value=value, download_date="2026-12-14",
        status=status, source=row["source"], unit=row["unit"],
    )
    conn.commit()


# --- metadata ------------------------------------------------------------------------------------


def test_metadata_has_15_domains_in_order_and_23_series():
    domains, series = dd.load_metadata()
    assert [d.display_order for d in domains] == list(range(1, 16))
    assert len(series) == 23
    assert sum(1 for s in series if s.is_primary) == 13  # Farmland and Art have no series
    assert {s.domain_code for s in series if s.is_primary} == {s.domain_code for s in series}


def test_metadata_notes_are_single_line_text():
    _, series = dd.load_metadata()
    assert all("\n" not in (s.notes or "") for s in series)


# --- connection and status -----------------------------------------------------------------------


def test_missing_db_is_handled(tmp_path):
    path = tmp_path / "nope.db"
    assert dd.open_readonly(path) is None
    assert dd.db_status(path).state == "missing"
    assert dd.load_points(None) == {}
    assert dd.load_pipeline_health(None).last_run_started is None
    assert not path.exists()  # reading never creates the file


def test_not_a_database_is_handled(tmp_path):
    path = tmp_path / "junk.db"
    path.write_bytes(b"this is not sqlite" * 50)
    assert dd.open_readonly(path) is None
    assert dd.db_status(path).state == "unreadable"


def test_empty_db_without_tables_and_with_tables(tmp_path):
    bare = tmp_path / "bare.db"
    sqlite3.connect(bare).close()
    assert dd.db_status(bare).state == "empty"
    conn = dd.open_readonly(bare)
    assert dd.load_points(conn) == {} and dd.load_pipeline_health(conn).last_run_by_source == ()
    conn.close()

    full = tmp_path / "full.db"
    init_db(full).close()
    assert dd.db_status(full).state == "empty"


def test_connection_is_read_only(tmp_path):
    path = tmp_path / "ro.db"
    init_db(path).close()
    conn = dd.open_readonly(path)
    try:
        conn.execute("INSERT INTO domain (code, name, display_order, coverage) VALUES ('X','X',1,'Low')")
        raise AssertionError("write should have failed")
    except sqlite3.OperationalError:
        pass
    finally:
        conn.close()


def test_empty_db_still_gives_15_no_data_rows(tmp_path):
    path = tmp_path / "e.db"
    init_db(path).close()
    conn = dd.open_readonly(path)
    domains, series = dd.load_metadata()
    rows = build_domain_rows(domains, series, dd.load_points(conn), TODAY)
    conn.close()
    assert len(rows) == 15 and not any(r.has_data for r in rows)
    assert all(r.direction is Direction.NO_DATA and r.colour == "grey" for r in rows)


# --- points and history --------------------------------------------------------------------------


def test_load_points_keeps_null_as_none_and_orders_by_date(tmp_path, conn):
    put(conn, "USDINR", "2026-12-11", 92.4)
    put(conn, "USDINR", "2026-12-09", 91.0)
    put(conn, "USDINR", "2026-12-10", None)
    path = tmp_path / "p.db"
    disk = sqlite3.connect(path)
    conn.backup(disk)
    disk.close()
    ro = dd.open_readonly(path)
    points = dd.load_points(ro)["USDINR"]
    ro.close()
    assert [p.obs_date for p in points] == ["2026-12-09", "2026-12-10", "2026-12-11"]
    assert [p.value for p in points] == [91.0, None, 92.4]
    r = compute_indicator(_meta("USDINR"), points, TODAY)
    assert r.latest_value == 92.4 and r.previous_value == 91.0  # NULL is skipped, never treated as 0


def _meta(code):
    return next(s for s in dd.load_metadata()[1] if s.code == code)


def test_history_frame_filters_and_drops_missing():
    from dashboard.indicators import Point

    pts = [Point("2026-01-01", 1.0), Point("2026-01-02", None), Point("2026-01-03", 3.0), Point("2026-01-04", 4.0)]
    frame = dd.history_frame(pts)
    assert list(frame["value"]) == [1.0, 3.0, 4.0]
    frame = dd.history_frame(pts, "2026-01-03", "2026-01-03")
    assert list(frame["value"]) == [3.0]
    assert dd.history_frame([]).empty
    assert dd.date_bounds(pts) == ("2026-01-01", "2026-01-04")
    assert dd.date_bounds([]) is None


# --- pipeline health -----------------------------------------------------------------------------


def test_pipeline_health(tmp_path, conn):
    def log(source, started, status, msg=None):
        conn.execute(
            "INSERT INTO fetch_log (series_id, source, started_at, finished_at, status, rows_fetched, error_message) "
            "VALUES (NULL, ?, ?, ?, ?, 3, ?)",
            (source, started, started, status, msg),
        )

    log("AMFI", "2026-12-13T10:00:00Z", "FAILED", "boom")
    log("AMFI", "2026-12-14T10:00:00Z", "SUCCESS")
    log("ECB", "2026-12-14T10:05:00Z", "PARTIAL", "one month missing")
    conn.commit()
    path = tmp_path / "h.db"
    disk = sqlite3.connect(path)
    conn.backup(disk)
    disk.close()
    ro = dd.open_readonly(path)
    health = dd.load_pipeline_health(ro)
    ro.close()
    assert health.last_run_started == "2026-12-14T10:05:00Z"
    latest = {r.source: r.status for r in health.last_run_by_source}
    assert latest == {"AMFI": "SUCCESS", "ECB": "PARTIAL"}
    assert [(r.source, r.status) for r in health.recent_problems] == [("ECB", "PARTIAL"), ("AMFI", "FAILED")]


def test_quality_facts_report_revisions_and_unit_mismatches(conn):
    put(conn, "USDINR", "2026-12-11", 92.4)
    put(conn, "USDINR", "2026-12-11", 92.5)
    conn.execute(
        "UPDATE observation SET unit = 'USD' WHERE series_id = "
        "(SELECT series_id FROM series WHERE code = 'USDINR')"
    )
    conn.commit()

    revisions, unit_mismatches = dd.load_quality_facts(conn)
    assert revisions == {"USDINR": 1}
    assert unit_mismatches == {"USDINR": 1}
    assert dd.load_quality_facts(None) == ({}, {})


# --- display -------------------------------------------------------------------------------------


def _rows_with(conn_points):
    domains, series = dd.load_metadata()
    return build_domain_rows(domains, series, conn_points, TODAY)


def test_summary_table_shape_and_no_data_rows():
    from dashboard.indicators import Point

    points = {
        "USDINR": [Point("2026-12-10", 92.0), Point("2026-12-11", 92.5)],
        "MF_NET_FLOW_TOTAL": [Point("2026-10-31", -9000.0), Point("2026-11-30", -4178.72)],
        "GOLD_SPOT_INR_OZ": [Point("2026-12-13", 340000.0, "final"), Point("2026-12-14", 343183.0, "provisional")],
    }
    table = summary_table(_rows_with(points))
    frame = table.frame
    assert len(frame) == 15 and list(frame["#"]) == [str(i) for i in range(1, 16)]

    fx = frame[frame["Domain"] == "Currency and FX"].iloc[0]
    assert fx["Trend"] == "\u25b2" and fx["Type"] == "PRICE" and fx["What changed"] == "price up"
    assert fx["Latest value"] == "92.50 INR" and fx["Change"] == "+0.50 INR" and fx["Change %"].endswith("%")

    mf = frame[frame["Domain"] == "Mutual funds"].iloc[0]
    assert mf["Flow sign"] == "Net outflow" and mf["What changed"] == "more inflow / less outflow"
    assert mf["Coverage"] == "High"

    gold = frame[frame["Domain"] == "Gold and silver"].iloc[0]
    assert "provisional" in gold["Flags"]

    farmland = frame[frame["Domain"] == "Farmland and timberland"].iloc[0]
    assert farmland["Trend"] == "\u2013" and farmland["Latest value"] == "No data"
    assert farmland["Coverage"] == "Low" and farmland["Reason / note"]

    equities = frame[frame["Domain"] == "Listed equities"].iloc[0]
    assert equities["Latest value"] == "No data" and "manual upload" in equities["Reason / note"]
    names = list(frame["Domain"])
    assert table.greyed[names.index("Listed equities")]  # no data: greyed
    assert table.greyed[names.index("Farmland and timberland")]
    assert not table.greyed[names.index("Mutual funds")]  # High coverage with data: not greyed
    assert not table.greyed[names.index("Currency and FX")]
    assert len(table.greyed) == 15 and len(table.directions) == 15


def test_summary_quality_status_and_reasons_are_visible():
    from dashboard.indicators import Point

    points = {"USDINR": [Point("2026-12-10", 92.0), Point("2026-12-11", 92.1)]}
    report = QualityReport("SUSPECT", ("Synthetic review reason.",))
    frame = summary_table(_rows_with(points), {"USDINR": report}).frame
    fx = frame[frame["Domain"] == "Currency and FX"].iloc[0]
    assert fx["Quality"] == "SUSPECT"
    assert "Synthetic review reason." in fx["Reason / note"]


def test_overlapping_fii_and_fpi_series_are_never_summed():
    from dashboard.indicators import Point

    points = {
        "EQ_FII_NET_NSE": [Point("2026-12-10", 100.0)],
        "EQ_DII_NET_NSE": [Point("2026-12-10", 200.0)],
        "EQ_FPI_NET_NSDL": [Point("2026-12-10", 300.0)],
    }
    rows = _rows_with(points)
    equities = next(row for row in rows if row.domain.code == "LISTED_EQUITIES")
    assert equities.primary.meta.code == "EQ_FII_NET_NSE"
    assert [(item.meta.code, item.latest_value) for item in equities.series] == [
        ("EQ_FII_NET_NSE", 100.0),
        ("EQ_DII_NET_NSE", 200.0),
        ("EQ_FPI_NET_NSDL", 300.0),
    ]
    frame = summary_table(rows).frame
    listed = frame[frame["Domain"] == "Listed equities"].iloc[0]
    assert listed["Latest value"].startswith("100.00")


def test_stale_row_is_tagged_and_explained():
    from dashboard.indicators import Point

    points = {"USDINR": [Point("2026-10-01", 90.0), Point("2026-10-02", 91.0)]}
    fx = summary_table(_rows_with(points)).frame.query("Domain == 'Currency and FX'").iloc[0]
    assert fx["Flags"].startswith("STALE") and "not today's" in fx["Reason / note"]


def test_pct_for_zero_base_shows_na_not_error():
    from dashboard.indicators import Point

    meta = _meta("USDINR")
    ind = compute_indicator(meta, [Point("2026-12-10", 0.0), Point("2026-12-11", 1.0)], TODAY)
    assert format_pct(ind) == "n/a"
    assert format_value(None, "INR") == "No data"


def test_series_table_marks_primary():
    rows = _rows_with({})
    mf = next(r for r in rows if r.domain.code == "MUTUAL_FUNDS")
    frame = series_table(mf.series).frame
    assert sum(frame["Series"].str.endswith("(primary)")) == 1
    assert set(frame["Latest value"]) == {"No data"}


def test_escape_md_neutralises_markup():
    out = escape_md("<script>alert(1)</script> **bold** [x](http://e)")
    assert "<script>" not in out and "\\<script\\>" in out
    assert "\\*\\*bold\\*\\*" in out and "\\[x\\]\\(http" in out
    assert escape_md(None) == ""
