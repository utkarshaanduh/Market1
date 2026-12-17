# Handoff: India Capital Flow Monitor

Written 2026-12-17 for an LLM (or person) continuing this work on another device. Read this file first,
then `india-capital-flow-monitor-plan.md`, which is the source of truth for scope and per-sub-task
completion notes. Where this file and the plan disagree, check the code and tests, then fix the document.

## 1. What the project is

A free-to-run, local-first tool for the 15 investment domains of the Indian capital-flow brief. It:

- pulls what public sources legitimately allow (daily, from GitHub Actions only: see section 3),
- stores history in one SQLite file, `data/capital_flow.db`,
- shows a Streamlit dashboard bound to 127.0.0.1 with a green up or red down triangle per domain
  (latest published value against the previous published value),
- exports the full history to Excel.

Out of scope for now: weighted scoring and ranking, alerts, and a predictive model.

Core rules that every change must keep:

- **Missing is never zero.** Missing is NULL in `observation.value` or an absent row. The UI shows "No data".
- Every row carries a metric type: `FLOW` (reported net inflow or outflow), `LEVEL` (a stock or balance),
  `PRICE` (a market price or yield), `PROXY` (an indirect indicator). A price move is never described as an inflow.
- Every row stores source, observation date, download date, `provisional` or `final` status, and unit.
- Each domain has a coverage label High, Medium or Low.
- NSE FII/DII and NSDL FPI both describe foreign flows. They stay separate series and are **never summed**.

## 2. Status of the nine sub-tasks (as of 2026-12-17)

| # | Sub-task | Status |
|---|---|---|
| 1 | Scaffold and data model | Done |
| 2 | Source verification (`docs/sources.md`) | Done |
| 3 | Fetchers and ingestion (`python -m fetchers.run`) | Done |
| 4 | Validation and data-quality checks | **Pending. Not started: no files written.** |
| 5 | Change-indicator logic (triangles) | Done |
| 6 | Dashboard | Done |
| 7 | Excel export | Done |
| 8 | Daily automation (GitHub Actions) | **Pending. Not started.** The only partly done part is the network guard (section 3). |
| 9 | Documentation and README | **Pending. Not started.** No `README.md` exists. |

Test state: `.venv\Scripts\python.exe -m pytest -q -W error` gives **194 passed**, no warnings (checked 2026-12-17).

### What exists instead of sub-task 4 (do not duplicate it)

`dashboard/indicators.py` has a minimal stale flag: latest `obs_date` against a per-frequency limit
(daily 5 days, weekly 12, fortnightly 21, monthly 46, quarterly 137). It does not detect gaps, outliers,
unit jumps or revisions, and the export has no quality column. Sub-task 4 should extend or replace that
stale logic, not run beside it.

## 3. HARD RULES from the user (they override anything else)

1. **The data sources are contacted only from a GitHub-hosted Actions runner, never from the user's device.**
   Do not run `python -m fetchers.run` with network access. Do not call `HttpClient` for real. Do not use
   curl, `Invoke-WebRequest` or a browser tool against the ECB, Frankfurter/Coin Metrics, AMFI, NSE, NSDL,
   RBI, CCIL, SEBI, MCX or NHB hosts. Do not add live-network tests. All tests use mocks or synthetic fixtures.
2. Reading `data/capital_flow.db` is fine. **Do not delete or modify the stored observations.**
3. Do not install packages unless unavoidable. If a new dependency is needed, apply the maintenance and
   vulnerability checks below and record it in `docs/dependencies.md`. A package-index lookup is the only
   network use allowed, and only if truly needed.
4. Do not trigger the workflow, and do not push on the user's behalf. Give the user the exact steps.

How the guard works (`fetchers/guard.py`): `require_network()` is called first in `HttpClient.get`, the only
place that makes requests. It allows a request only when `GITHUB_ACTIONS == "true"` and
`RUNNER_ENVIRONMENT == "github-hosted"`. A self-hosted runner also sets `GITHUB_ACTIONS`, so the second
variable is required. There is no override setting. Off a runner, `python -m fetchers.run` prints a notice,
runs no automatic fetcher, logs nothing as FAILED, and exits 0. It still loads files from `uploads/`, which
need no network. **Limits:** the guard stops accidental use only. It does not stop someone who edits the code
or sets the two variables by hand. `tests/test_guard.py` and `tests/test_http.py` cover it.

Consequences for sub-task 8: the workflow must use `runs-on: ubuntu-latest` (a GitHub-hosted label), never
`self-hosted`, or the guard blocks every fetcher.

History that matters: on 2026-12-14, before this rule existed, the sub-task 2 and 3 work did contact the ECB,
Frankfurter/Coin Metrics and AMFI from the user's machine, and the stored data came from those runs. No live
fetch has been run since the rule.

### Security rules (from the user's global rules, summarised)

- Use the latest stable version of every package. Check it is maintained (release or commit within 6 months),
  has no known vulnerabilities, and has a compatible licence (Apache 2.0, MIT, BSD preferred). Never
  recommend end-of-life software. Use lock or pinned requirements.
- No hardcoded secrets. No secrets are needed for this project. Keep `.gitignore` current.
- Bind services to 127.0.0.1, never 0.0.0.0. Use HTTPS with certificate validation and timeouts.
- Parameterised SQL only. Validate input. Return generic errors, not stack traces. Do not log sensitive data.
- Containers, if ever used: Red Hat UBI minimal image, non-root user.
- If a request conflicts with these rules, explain why and offer a compliant alternative.

`openpyxl` was deliberately not used (last release 2024-06, outside the 6-month window). The Excel export uses
pandas with XlsxWriter, and tests read the workbook back with python-calamine.

## 4. Repository map

```
india-capital-flow-monitor-plan.md   plan + completion notes per sub-task (source of truth)
HANDOFF.md                           this file
requirements.txt                     pinned: pandas 3.1.2, PyYAML 6.0.4, requests 2.34.2, streamlit 1.68.0,
                                     XlsxWriter 3.3.6, pytest 9.2.0, python-calamine 0.10.0
pytest.ini                           pythonpath = ., testpaths = tests
.streamlit/config.toml               turns off Streamlit usage statistics
config/series.yaml                   registry: 15 domains, 23 series (frequency, metric_type, unit, access, coverage, verified)
db/schema.sql                        tables: domain, series, observation, observation_revision, fetch_log
db/database.py                       init_db, connect, upsert_observation (ON CONFLICT upsert)
db/normalize.py                      parse_number, to_inr_crore, to_iso_date, units
db/registry.py                       load/validate the YAML, series_access(), sync_registry()
fetchers/                            base, http, guard, store, run, amfi, ecb, frankfurter, tables, uploads
dashboard/                           app (Streamlit layout), data (read-only DB), display, indicators, export, terms
docs/                                sources.md, uploads.md, dependencies.md
tests/                               194 tests, all synthetic or mocked
data/capital_flow.db                 the stored history (git-ignored, see section 6)
uploads/                             drop-folder for manual files (git-ignored, currently empty)
```

Schema notes: `UNIQUE (series_id, obs_date)`. A trigger writes `observation_revision` whenever `value` or
`status` changes on an existing row. `access` (AUTOMATED, MANUAL_UPLOAD, NONE) lives in the YAML, not the DB.
Quality statuses are meant to be computed, not stored.

## 5. What data really exists

Stored 2026-12-14 (1,159 observations, 0 revisions, no NULL and no zero values):

| Series | Rows | Date range | Notes |
|---|---|---|---|
| MF_NET_FLOW_TOTAL | 6 | 2026-06-30 to 2026-11-30 | AMFI Grand Total; includes liquid and overnight funds |
| MF_AUM_TOTAL | 6 | same | AUM includes market movement; not a flow |
| GOLD_ETF_NET_FLOW | 6 | same | AMFI "Gold ETF" row |
| USDINR | 254 | 2025-12-15 to 2026-12-11 | ECB cross rate, not the RBI rate; business days only |
| GOLD_SPOT_INR_OZ | 261 | 2025-12-15 to 2026-12-14 | International spot, not the Indian price; latest is provisional |
| SILVER_SPOT_INR_OZ | 261 | same | Same caveats |
| BTC_USD_PRICE | 365 | 2025-12-14 to 2026-12-13 | Coin Metrics via Frankfurter, CC BY-NC 4.0 |

Domains with real data: Mutual funds, Gold and silver, Currency and FX, Crypto (4 of 15). The other 11 show
"No data": Listed equities, Government bonds, Corporate debt, Cash and bank deposits, Commodities, REITs and
InvITs, Real estate, Farmland and timberland, Private equity and venture capital, Private credit, Art and
collectibles. 7 of 23 series have data.

Why: almost every official Indian flow source forbids or blocks automation (details and quoted terms in
`docs/sources.md`). NSE, NSDL, RBI, SEBI, NHB and the REIT prices are **manual upload**. CCIL, MCX, AMFI SIP and
the SEBI category-wise AIF figure have **no usable route**. Manual-upload parsers do not exist yet because no
real sample file was available (`PARSERS` is empty; see `docs/uploads.md`).

Observations from a read-only look at the stored data on 2026-12-17 (not yet part of any report; sub-task 4
should confirm them):

- USDINR has six missing weekdays: 2025-12-25, 2025-12-26, 2026-01-01, 2026-04-03, 2026-04-06, 2026-05-01.
  They look like ECB non-publishing days. They must not be flagged as faults.
- Gold and silver, weekdays only, have no gaps. BTC, every day, has no gaps.
- Large one-day moves on 2026-02-02: gold -9.6% and silver -23.0%. BTC fell 14.8% on 2026-12-04 and USDINR fell
  1.6% on 2026-02-03. Whether these are real market moves or data errors was **not checked**.
- MF_NET_FLOW_TOTAL swings between about -133,376 and +235,902 crore across the six months.

## 6. Setting up on another device

1. Install Python 3.12 (the project was built on 3.12.10). Create the environment:
   ```
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   The `.venv` folder is not portable; do not copy it.
2. Get the code. `git` is initialised with one commit on `main` and an `origin` remote
   (`https://github.com/utkarshaanduh/Market.git`). Whether the latest local state has been pushed was not
   checked; compare `git status` and `git log` with the remote.
3. **The database is not in git.** `.gitignore` ignores `data/`, `*.db`, `uploads/`, `*.xlsx` and `.bob/`. Copy
   `data/capital_flow.db` (about 245 KB) across by hand, or the dashboard starts empty. Do not run the fetchers
   on the new device to rebuild it (hard rule 1).
4. Check: `.venv\Scripts\python.exe -m pytest -q -W error` should give 194 passed.
5. Run the dashboard (it only reads the database):
   ```
   .venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1
   ```
   Then open http://127.0.0.1:8501. The dashboard was checked headlessly with Streamlit's `AppTest` (no
   exceptions, 6 tabs, 1 download button). Nobody has looked at it in a browser, so layout is unreviewed.

`.bob/inspect_db.py` is a throwaway read-only inspection script from this session. It is git-ignored and safe
to delete.

## 7. What is left, in the order the user asked for

### Sub-task 4: validation and data-quality checks

- A pure-Python module (for example `db/quality.py`) that computes a status per series from the DB, not stored:
  OK, STALE, MISSING (no data), GAPS (expected dates missing inside the history), REVISED (rows in
  `observation_revision`), SUSPECT (outlier by a robust method such as median/MAD or a large relative jump, and
  unit or scale jumps), each with a list of reasons. Missing is never zero.
- Gaps must use the series frequency and its calendar. Weekends and non-publishing days must not be flagged for
  daily market series. USDINR (ECB business days and holidays), gold and silver (weekdays only), and BTC
  (every day) differ, and each must be documented.
- Conservative thresholds in one config place. Reuse the stale logic from `dashboard/indicators.py`.
- A check and test that NSE FII and NSDL FPI series are never summed or combined (domain roll-up and export),
  with a documented overlap list.
- Show quality in the dashboard (summary table, per-series detail, coverage and health panel). Add a quality
  column and reasons to the Excel Metadata sheet, and a status column to the History sheet if it fits cleanly.
  Existing tests (`tests/test_export.py` checks exact column lists) must be updated deliberately and kept passing.
- Unit tests with synthetic data only. Run it read-only on the real database and report the findings.

### Sub-task 8: daily automation

- Create `.github/workflows/daily-update.yml`: `schedule` cron (UTC, once a day after Indian market close) and
  `workflow_dispatch`; `runs-on: ubuntu-latest` only; pinned latest-stable Python; pinned action versions
  (full commit SHAs only if verifiable without network, otherwise the major tag, and say so); least-privilege
  `permissions`; a concurrency group; a timeout; `pip install -r requirements.txt`; tests first, then
  `python -m fetchers.run`, then publish the database. The `.github/` folder currently holds only unrelated
  `modernize` files.
- Choose and document how the database persists between runs (so history accumulates and re-writes stay
  idempotent) and how the user gets the file for the local dashboard: workflow artifact, a data branch, or a
  release asset, with the trade-offs and one recommendation. Make `.gitignore` consistent with the choice
  (it currently ignores `data/` and `*.db`).
- Make exit-code behaviour explicit. `fetchers.run` exits 1 if any source FAILED or was PARTIAL, but the job
  must still publish what succeeded. Print a clear per-source summary.
- Add a test that parses the workflow YAML and asserts: GitHub-hosted `runs-on`, no `self-hosted`, minimal
  permissions, and tests before the fetch step. Do not trigger the workflow.
- Record in the plan that cloud-IP reachability is unverified and the first Actions run is the test.
- Give the user the exact steps to push and run it. Downloading the finished database from GitHub is not a
  call to the data sources, but note it against the user's wording of the rule.

### Sub-task 9: documentation

`README.md` at the top level and pages in `docs/`: what the project is; the 15 domains and what data really
exists (real, manual upload, no route); metric types and why price, AUM and open interest are not flows; the
triangle logic; coverage labels; quality statuses; sources and terms (link to `docs/sources.md`, do not copy);
the network rule, how the guard works and its limits; running the dashboard locally; how the daily job works
and how to get the database; how to add a source or asset class; how to add an upload parser; limitations
(missing is not zero, international spot gold, AMFI Grand Total includes liquid and overnight funds, no
predictions yet). No marketing language and no unverified claims.

### Finish

Run `.venv\Scripts\python.exe -m pytest -q -W error` (no warnings), confirm the dashboard still loads headlessly
with Streamlit `AppTest`, mark sub-tasks 4, 8 and 9 done in the plan with completion notes, and list what is
still blocked.

## 8. Blocked on things from the user

- **Upload parsers** (NSE FII/DII, NSDL FPI, RBI WSS, SEBI bulletin, RESIDEX, REIT prices): need real sample
  files. Never guess a layout or a unit. Fail loudly on unrecognised columns. See `docs/uploads.md`.
- **V2 Excel tracker mapping:** the tracker `.xlsx` was never in the workspace.
- **First real GitHub Actions run:** cloud-IP reachability of ECB, Frankfurter and AMFI is untested.
- **Firm confirmation:** whether downloading the database from GitHub to the device fits the firm's rule.
- Open decisions in the plan: written permission or licensed feeds for NSE, NSDL and CCIL; an IBJA
  subscription for domestic gold and silver; which REIT/InvIT to track; unread terms pages (SEBI, RESIDEX
  Disclaimer, FBIL, CCIL user guide).

## 9. Known limitations to keep visible

- AMFI history is capped at 6 months (`MAX_MONTHS_PER_RUN`); earlier months were not checked for layout changes.
  The AMFI worksheet name changes between months, so the fetcher finds the sheet by its header row.
- AMFI Grand Total includes liquid and overnight funds, so it is not a retail flow.
- Gold and silver are international spot, not Indian domestic prices (the gap was about 12% on 2026-12-11; cause
  not verified). Frankfurter publishes no terms or service level, so use is best effort.
- USDINR is an ECB-derived cross rate, not the RBI or FBIL rate. Cite the ECB wherever it is shown.
- Coin Metrics BTC data is CC BY-NC 4.0: attribute it and keep to non-commercial use. AMFI terms: personal,
  non-commercial use only.
- `jinja2` (transitive via Streamlit) was last released outside the 6-month window; it is recorded as a known
  exception in `docs/dependencies.md`. A Mend or similar dependency scan is not set up yet.
- The FLOW sign convention lives in one place, `flow_sign()` in `dashboard/indicators.py`: positive means net
  inflow, negative means net outflow. A loader for a source with the opposite sign must flip it before storing.
- No predictive model exists, by design.

## 10. Prompt to give the next LLM

> Read `HANDOFF.md` and then `india-capital-flow-monitor-plan.md` before doing anything. Follow the hard rules in
> section 3 of HANDOFF.md: no network access to any data source from this device, no changes to stored
> observations, no new packages unless unavoidable. Then implement sub-tasks 4, 8 and 9 in that order, run
> `.venv\Scripts\python.exe -m pytest -q -W error`, and update the plan and HANDOFF.md as you go.
