"""India Capital Flow Monitor: Streamlit dashboard.

Run (bound to localhost only):
    .venv\\Scripts\\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1

The app reads data/capital_flow.db and config/series.yaml. Locally it never makes network requests;
hosted mode retrieves only the published SQLite file from GitHub, never financial source data. Text from
the registry or database is shown through Streamlit text widgets or ``escape_md``; unsafe HTML is not used.
"""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# `streamlit run dashboard/app.py` puts dashboard/ on sys.path, not the project root.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit.errors import StreamlitSecretNotFoundError  # noqa: E402

from dashboard import data as dd  # noqa: E402
from dashboard.display import escape_md, series_table, style_table, summary_table, unit_label  # noqa: E402
from dashboard.export import export_workbook  # noqa: E402
from dashboard.indicators import Point, build_domain_rows  # noqa: E402
from dashboard.terms import scope_note, terms_for  # noqa: E402
from db.quality import QualityReport, assess_series  # noqa: E402
from dashboard.remote_database import RemoteDatabaseError, download_database, install_database  # noqa: E402

DB_PATH = _ROOT / "data" / "capital_flow.db"
TRIANGLE_NOTE = (
    "Triangles compare the latest value with the previous PUBLISHED value of the same series, at the "
    "series' own frequency. That is not always yesterday: a monthly series compares month to month, and a "
    "daily series skips weekends and holidays. Green up, red down, grey dash = no data or nothing to compare. "
    "A triangle on a price (PRICE), balance (LEVEL) or indirect indicator (PROXY) is not a capital inflow; "
    "only FLOW series are read as inflow or outflow."
)
STALE_NOTE = (
    "Quality is computed from stored observations, their frequency, recorded revisions and units. "
    "Large moves are flagged for review, not changed or discarded. Weekday series tolerate up to two "
    "missing sessions because source-specific holiday calendars are not available."
)
MF_CODES = ("MF_NET_FLOW_TOTAL", "MF_AUM_TOTAL", "GOLD_ETF_NET_FLOW", "MF_SIP_INFLOW")
FPI_DII_CODES = ("EQ_FII_NET_NSE", "EQ_DII_NET_NSE", "EQ_FPI_NET_NSDL")
RANGES = {"Last 30 days": 30, "Last 90 days": 90, "Last 365 days": 365, "All": None}
st.set_page_config(page_title="India Capital Flow Monitor", layout="wide")


# --- Cached loaders (read-only) -----------------------------------------------------------------


def _db_version() -> float:
    try:
        return DB_PATH.stat().st_mtime
    except OSError:
        return 0.0


@st.cache_data(show_spinner=False, ttl=3300)
def _remote_database(token: str) -> bytes:
    return download_database(token)


def _refresh_hosted_database() -> str | None:
    try:
        github_secrets = st.secrets.get("github", {})
    except StreamlitSecretNotFoundError:
        return None
    token = github_secrets.get("read_token") if hasattr(github_secrets, "get") else None
    if not token:
        return None
    try:
        install_database(_remote_database(token), DB_PATH)
    except RemoteDatabaseError as exc:
        return str(exc)
    return None


@st.cache_data(show_spinner=False)
def load_all(db_version: float):
    """Everything the page needs, read once per DB change."""
    domains, series = dd.load_metadata()
    conn = dd.open_readonly(DB_PATH)
    try:
        points = dd.load_points(conn)
        health = dd.load_pipeline_health(conn)
        quality_facts = dd.load_quality_facts(conn)
    finally:
        if conn is not None:
            conn.close()
    return domains, series, points, health, quality_facts, dd.db_status(DB_PATH)


@st.cache_data(show_spinner=False)
def make_export(db_version: float, start: str | None, end: str | None, domain_codes: tuple[str, ...]) -> bytes:
    conn = dd.open_readonly(DB_PATH)
    try:
        return export_workbook(conn, start=start, end=end, domain_codes=domain_codes)
    finally:
        if conn is not None:
            conn.close()


# --- Views --------------------------------------------------------------------------------------


def show_table(table) -> None:
    st.dataframe(style_table(table), hide_index=True, width="stretch")


def date_range_picker(points: list[Point], key: str) -> tuple[str | None, str | None]:
    bounds = dd.date_bounds(points)
    if bounds is None:
        return None, None
    lo, hi = date.fromisoformat(bounds[0]), date.fromisoformat(bounds[1])
    choice = st.radio("Range", [*RANGES, "Custom"], horizontal=True, key=f"{key}_range", index=len(RANGES) - 1)
    if choice == "Custom":
        picked = st.date_input("Dates", value=(lo, hi), min_value=lo, max_value=hi, key=f"{key}_dates")
        if isinstance(picked, tuple) and len(picked) == 2:
            return picked[0].isoformat(), picked[1].isoformat()
        return None, None  # the user has only picked one end so far
    days = RANGES[choice]
    return ((hi - timedelta(days=days)).isoformat() if days else None), None


def series_history(
    ind, points: list[Point], key: str, quality: QualityReport | None = None
) -> None:
    meta = ind.meta
    st.markdown(f"**{escape_md(meta.name)}**")
    st.caption(
        escape_md(f"{meta.metric_type} | {meta.frequency.capitalize()} | {unit_label(meta.unit)} | Source: {meta.source}")
    )
    if quality:
        st.caption(escape_md(f"Quality: {quality.status}. {' '.join(quality.reasons)}"))
    note = scope_note(meta)
    if note:
        st.caption(escape_md(note))
    if not ind.has_data:
        st.info(f"No data. {ind.reason}")
        return
    start, end = date_range_picker(points, key)
    frame = dd.history_frame(points, start, end)
    if frame.empty:
        st.info("No published values in this date range.")
    else:
        if meta.metric_type == "FLOW":
            st.bar_chart(frame["value"], height=240)
        else:
            st.line_chart(frame["value"], height=240)
        st.caption(f"{len(frame)} published values shown. Gaps are gaps; nothing is filled in or interpolated.")
    with st.expander("Series notes, source and terms"):
        st.text(f"Source: {meta.source}")
        if meta.url and meta.url != "n/a":
            st.text(f"Source location: {meta.url}")
        st.text(f"Terms / attribution: {terms_for(meta)}")
        if meta.notes:
            st.text(f"Notes: {meta.notes}")
        st.text(f"Verified route: {'yes' if meta.verified else 'no'}")


def view_summary(rows, quality_by_code) -> None:
    st.subheader("All 15 domains")
    st.info(TRIANGLE_NOTE)
    st.caption(STALE_NOTE)
    with_data = sum(1 for r in rows if r.has_data)
    st.write(
        f"{with_data} of {len(rows)} domains have data. Greyed rows have Low coverage or no data; "
        "the reason is in the last column."
    )
    show_table(summary_table(rows, quality_by_code))


def view_domain(rows, points_by_code, quality_by_code) -> None:
    names = {r.domain.name: r for r in rows}
    chosen = st.selectbox("Domain", list(names), key="domain_pick")
    row = names[chosen]
    st.markdown(f"### {escape_md(row.domain.name)}")
    st.caption(escape_md(f"Coverage: {row.domain.coverage}. {row.domain.coverage_note or ''}"))
    if not row.series:
        st.info(f"No data. {row.reason}")
        return
    show_table(series_table(row.series, quality_by_code))
    for ind in row.series:
        st.divider()
        series_history(
            ind, points_by_code.get(ind.meta.code, []), key=f"hist_{ind.meta.code}",
            quality=quality_by_code.get(ind.meta.code),
        )


def view_mutual_funds(indicators, quality_by_code) -> None:
    st.subheader("Mutual funds (AMFI monthly report)")
    st.caption(
        "Monthly data only. Net flow is a FLOW series; AUM is a LEVEL (it includes market movement, so a rise "
        "is not necessarily inflow). Gold ETF flow comes from the same AMFI report."
    )
    chosen = [indicators[c] for c in MF_CODES if c in indicators]
    show_table(series_table(chosen, quality_by_code))
    for ind in chosen:
        if not ind.has_data:
            st.info(f"{ind.meta.code}: No data. {ind.reason}")


def view_fpi_dii(indicators, points_by_code, quality_by_code) -> None:
    st.subheader("FPI vs DII (daily net flows)")
    st.caption(
        "NSE FII and DII (all exchanges) and NSDL FPI overlap in what they describe. They are separate series "
        "and are never added together."
    )
    chosen = [indicators[c] for c in FPI_DII_CODES if c in indicators]
    if not any(i.has_data for i in chosen):
        st.warning(
            "No data - waiting for NSE/NSDL upload. Both sources forbid automated collection, so the official "
            "files must be uploaded by hand. Nothing is estimated or filled in."
        )
    show_table(series_table(chosen, quality_by_code))
    with_data = [i for i in chosen if i.has_data]
    if with_data:
        merged = pd.concat(
            {i.meta.code: dd.history_frame(points_by_code.get(i.meta.code, []))["value"] for i in with_data}, axis=1
        )
        st.line_chart(merged, height=260)


def view_health(series, points_by_code, rows, health, quality_by_code) -> None:
    st.subheader("Data coverage and health")
    with_data_series = [s for s in series if any(p.value is not None for p in points_by_code.get(s.code, []))]
    c1, c2, c3 = st.columns(3)
    c1.metric("Series with data", f"{len(with_data_series)} of {len(series)}")
    c2.metric("Domains with data", f"{sum(1 for r in rows if r.has_data)} of {len(rows)}")
    c3.metric("Last pipeline run (UTC)", health.last_run_started or "never")

    coverage = pd.DataFrame(
        [
            {
                "Domain": r.domain.name,
                "Coverage": r.domain.coverage,
                "Series with data": f"{sum(1 for i in r.series if i.has_data)} of {len(r.series)}",
                "Primary series has data": "yes" if r.has_data else "no",
                "Primary quality": quality_by_code.get(r.primary.meta.code).status
                if r.primary and quality_by_code.get(r.primary.meta.code) else "MISSING",
                "Reason / note": r.reason or "",
            }
            for r in rows
        ]
    )
    st.dataframe(coverage, hide_index=True, width="stretch")

    st.markdown("**Quality status by series**")
    quality_counts = pd.Series(
        [report.status for report in quality_by_code.values()], dtype="string"
    ).value_counts().rename_axis("Status").reset_index(name="Series")
    st.dataframe(quality_counts, hide_index=True, width="stretch")

    st.markdown("**Latest fetch per source**")
    if health.last_run_by_source:
        st.dataframe(
            pd.DataFrame(
                [
                    {"Source": r.source, "Started (UTC)": r.started_at, "Status": r.status,
                     "Rows fetched": r.rows_fetched, "Inserted": r.rows_inserted, "Updated": r.rows_updated,
                     "Message": r.error_message or ""}
                    for r in health.last_run_by_source
                ]
            ),
            hide_index=True, width="stretch",
        )
    else:
        st.info("No fetch runs recorded yet.")

    st.markdown("**Recent failures and partial runs**")
    if health.recent_problems:
        st.dataframe(
            pd.DataFrame(
                [{"Source": r.source, "Started (UTC)": r.started_at, "Status": r.status,
                  "Message": r.error_message or ""} for r in health.recent_problems]
            ),
            hide_index=True, width="stretch",
        )
    else:
        st.success("No failed or partial runs recorded.")
    st.caption(
        "Series without data are expected for sources that need a manual upload or have no permitted route; "
        "they are not errors."
    )


def view_export(domains, points_by_code, version) -> None:
    st.subheader("Excel export")
    st.caption(
        "History sheet (long format) plus a Metadata sheet with sources, terms and attribution. "
        "Missing values are blank cells, never 0."
    )
    names = {d.name: d.code for d in domains}
    chosen = st.multiselect("Domains", list(names), default=list(names), key="export_domains")
    all_dates = [p.obs_date for pts in points_by_code.values() for p in pts]
    if all_dates:
        lo, hi = date.fromisoformat(min(all_dates)), date.fromisoformat(max(all_dates))
        picked = st.date_input("Date range", value=(lo, hi), min_value=lo, max_value=hi, key="export_dates")
        if not (isinstance(picked, tuple) and len(picked) == 2):
            st.info("Pick both a start and an end date.")
            return
        start, end = picked[0].isoformat(), picked[1].isoformat()
    else:
        start = end = None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    st.download_button(
        "Download history (.xlsx)",
        data=make_export(version, start, end, tuple(names[n] for n in chosen)),
        file_name=f"capital_flow_history_{stamp}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="export_button",
    )
    st.caption(
        "Attribution: USD/INR is derived from European Central Bank reference rates. BTC/USD is Coin Metrics "
        "data (CC BY-NC 4.0, non-commercial). Gold and silver are international spot prices."
    )


def main() -> None:
    st.title("India Capital Flow Monitor")
    sync_error = _refresh_hosted_database()
    if sync_error:
        st.warning("Could not check for a newer hosted database. Showing the most recent available copy.")
    version = _db_version()
    domains, series, points_by_code, health, quality_facts, status = load_all(version)

    if status.state == "missing":
        st.warning("No database is available yet. Configure the hosted GitHub read token or add a local database.")
    elif status.state == "unreadable":
        st.error("The database file could not be read. All domains show 'No data'.")
    elif status.state == "empty":
        st.warning("The database has no observations yet. All domains show 'No data'.")

    today = datetime.now(timezone.utc).date()
    revisions, unit_mismatches = quality_facts
    quality_by_code = {
        meta.code: assess_series(
            meta, points_by_code.get(meta.code, ()), today,
            revision_count=revisions.get(meta.code, 0),
            unit_mismatch_count=unit_mismatches.get(meta.code, 0),
        )
        for meta in series
    }
    rows = build_domain_rows(domains, series, points_by_code, today)
    indicators = {i.meta.code: i for r in rows for i in r.series}
    if status.state == "ok":
        st.caption(
            f"Read from {status.observation_count:,} stored observations. "
            "This app does not contact financial data sources. Hosted mode refreshes its database from GitHub."
        )

    tabs = st.tabs(["Summary", "Domain detail", "Mutual funds", "FPI vs DII", "Coverage and health", "Export"])
    with tabs[0]:
        view_summary(rows, quality_by_code)
    with tabs[1]:
        view_domain(rows, points_by_code, quality_by_code)
    with tabs[2]:
        view_mutual_funds(indicators, quality_by_code)
    with tabs[3]:
        view_fpi_dii(indicators, points_by_code, quality_by_code)
    with tabs[4]:
        view_health(series, points_by_code, rows, health, quality_by_code)
    with tabs[5]:
        view_export(domains, points_by_code, version)


@st.fragment(run_every="1h")
def refreshable_main() -> None:
    main()


refreshable_main()
