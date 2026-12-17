# Handoff: India Capital Flow Monitor

Written 2026-12-18 for an LLM (or person) continuing this work on another device. Read this file first,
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

## 2. Status of the nine sub-tasks (as of 2026-12-18)

| # | Sub-task | Status |
|---|---|---|
| 1 | Scaffold and data model | Done |
| 2 | Source verification (`docs/sources.md`) | Done |
| 3 | Fetchers and ingestion (`python -m fetchers.run`) | Done |
| 4 | Validation and data-quality checks | Done; computed statuses, dashboard/export integration and synthetic tests. Real DB scan unavailable in this checkout. |
| 5 | Change-indicator logic (triangles) | Done |
| 6 | Dashboard | Done |
| 7 | Excel export | Done |
| 8 | Daily automation (GitHub Actions) | Triggered on 2026-12-18; ECB and Frankfurter succeeded, AMFI parser failed. Database persistence and artifact upload completed. |
| 9 | Documentation and README | Done; README and quality, automation and operations guides added. |

Test state: `.venv\Scripts\python.exe -m pytest -q -W error` gives **217 passed**, no test warnings (checked 2026-12-18). Streamlit `AppTest` reports 0 exceptions, 6 tabs and 1 download button against the missing-database path.

### Quality implementation

`db/quality.py` computes statuses without writing to SQLite. Existing stale windows are reused. The dashboard and workbook show status/reasons; full details and thresholds are in `docs/data-quality.md`. Calendar-specific holidays are not modeled: non-BTC daily series count weekdays and tolerate up to two missed sessions. Quality findings on the historical database remain unverified because `data/capital_flow.db` is absent from this checkout.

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
README.md                            project overview, coverage, setup and semantics
requirements.txt                     pinned: pandas 3.1.2, PyYAML 6.0.4, requests 2.34.2, streamlit 1.68.0,
                                     XlsxWriter 3.3.6, pytest 9.2.0, python-calamine 0.10.0
pytest.ini                           pythonpath = ., testpaths = tests
.streamlit/config.toml               turns off Streamlit usage statistics
config/series.yaml                   registry: 15 domains, 23 series (frequency, metric_type, unit, access, coverage, verified)
db/schema.sql                        tables: domain, series, observation, observation_revision, fetch_log
db/database.py                       init_db, connect, upsert_observation (ON CONFLICT upsert)
db/normalize.py                      parse_number, to_inr_crore, to_iso_date, units
db/quality.py                        computed quality statuses and thresholds
db/registry.py                       load/validate the YAML, series_access(), sync_registry()
fetchers/                            base, http, guard, store, run, amfi, ecb, frankfurter, tables, uploads
dashboard/                           app (Streamlit layout), data (read-only DB), display, indicators, export, terms
docs/                                sources.md, uploads.md, dependencies.md, data-quality.md, automation.md, operations.md
.github/workflows/daily-update.yml   scheduled hosted-runner fetch and DB persistence
tests/                               216 tests, synthetic or mocked; workflow YAML is statically checked
data/capital_flow.db                 historical DB is absent in this checkout (git-ignored)
uploads/                             drop-folder for manual files (git-ignored, currently empty)
```

Schema notes: `UNIQUE (series_id, obs_date)`. A trigger writes `observation_revision` whenever `value` or
`status` changes on an existing row. `access` (AUTOMATED, MANUAL_UPLOAD, NONE) lives in the YAML, not the DB.
Quality statuses are meant to be computed, not stored.

## 5. What data really exists

Historical snapshot from 2026-12-14 (1,159 observations, 0 revisions, no NULL and no zero values; the SQLite file is not present in this checkout):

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

Observations from a read-only look at that historical database on 2026-12-17 (not rechecked here because the file is absent):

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
2. The current local `origin` is `https://github.com/utkarshaanduh/Market1.git`; the old `Market` URL is retained as remote `market`. Local implementation changes have not been pushed. Push to Market1 only when requested by the user.
3. **The database is not in the source branch.** The workflow persists it on the `data` branch and uploads a 90-day run artifact. Follow `docs/automation.md` to download it into local `data/`; without it, the dashboard starts empty. Do not run automatic fetchers on the device.
4. Check: `.venv\Scripts\python.exe -m pytest -q -W error` should give 216 passed for this implementation.
5. Run the dashboard (it only reads the database):
   ```
   .venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1
   ```
   Then open http://127.0.0.1:8501. The dashboard was checked headlessly with Streamlit's `AppTest` (no
   exceptions, 6 tabs, 1 download button). Nobody has looked at it in a browser, so layout is unreviewed.

`.bob/inspect_db.py` is a throwaway read-only inspection script from this session. It is git-ignored and safe
to delete.

## 7. Implementation progress

### Sub-task 4: validation and data-quality checks

- Implemented. `db/quality.py` computes statuses and reasons; `dashboard/data.py` reads revision/unit facts;
  dashboard and Excel show quality without writing to SQLite. See `docs/data-quality.md`. Synthetic coverage
  includes cadence gaps, stale data, revisions, unit errors, relative changes, scale jumps, MAD outliers and
  the NSE/NSDL no-summing rule. The historical database is absent from this checkout, so no real-data quality
  report could be made.

### Sub-task 8: daily automation

- Implemented in `.github/workflows/daily-update.yml`: 11:30 UTC schedule and manual dispatch, `ubuntu-latest`,
  Python 3.12, `contents: write`, concurrency and timeout. Tests run before fetch. SQLite persists on the
  `data` branch and is attached as a 90-day artifact. Failed/partial sources are summarized, successful rows
  are still published, and the job then reports failure. Static workflow tests pass. User-triggered run #2
  (2026-12-18, commit `8089634`) reached AMFI, ECB and Frankfurter; ECB and Frankfurter succeeded, while AMFI
  failed with `scheme table sheet not found exactly once`. Persistence and artifact upload completed. The
  parser now selects by the complete semantic header; it needs the next Actions run for live confirmation.
  Only registry `AUTOMATED` sources run; see `docs/automation.md`.

### Sub-task 9: documentation

- Implemented in `README.md`, `docs/data-quality.md`, `docs/automation.md` and `docs/operations.md`, alongside
  the existing source, upload and dependency references. Local links were checked. Claims distinguish
  configured routes from stored data; the local database is absent.

### Finish

- Done for this checkout: 217 tests pass with warnings treated as errors; Streamlit `AppTest` reports zero
  exceptions, 6 tabs and 1 download button. The user-triggered Actions run confirmed ECB/Frankfurter access,
  persisted the database and uploaded its artifact; AMFI parsing needs live re-verification after the fix.

## 8. Blocked on things from the user

- **Local historical database:** `data/capital_flow.db` is absent from this checkout; download the workflow artifact after the first successful Actions run if it is permitted by the applicable device policy.
- **Upload parsers** (NSE FII/DII, NSDL FPI, RBI WSS, SEBI bulletin, RESIDEX, REIT prices): need real sample
  files and confirmed units. Never guess a layout. See `docs/uploads.md`.
- **V2 Excel tracker mapping:** the tracker `.xlsx` was never in the workspace.
- **AMFI live confirmation:** the first Actions run retrieved a readable report but the previous parser did not find the expected sheet. The header-selection fix is tested synthetically and must be confirmed by another Actions run after push.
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

> Read `HANDOFF.md`, `india-capital-flow-monitor-plan.md` and `docs/automation.md` before changing the workflow.
> Do not trigger Actions or push without explicit user instruction. Keep source calls on GitHub-hosted Actions,
> and do not bypass source terms, CAPTCHAs or access blocks; use only registry routes marked AUTOMATED. Ask the
> user for real sample files before writing upload parsers. The local historical database is currently absent.
