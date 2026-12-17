# India Capital Flow Monitor — Plan (MVP)

## Top-Level Overview

**Goal:** A free-to-run app that updates once a day, pulls data for as many of the 15 investment domains as public sources allow, stores it as history, and shows a dashboard. Each domain has a green up-triangle or red down-triangle showing whether its latest value rose or fell against the previous published value. The full history can be downloaded as Excel.

**Out of scope for this phase (deferred):** the 40/20/20/10/10 weighted scoring and ranking, alerts and notifications, and the predictive model with backtesting. The database is designed so they can be added later without redesign.

**Core rules (from the requirements):**
- Missing data is never treated as zero. It is shown as a grey dash with the label "No data".
- Every row is tagged with a metric type so that price moves are never presented as capital inflows:
  - `FLOW`: actual reported net buy or sell, or net inflow or outflow (e.g. FII/DII, FPI, AMFI category flows).
  - `LEVEL`: a stock or balance (e.g. deposits, AUM, forex reserves). A rise is not necessarily a flow.
  - `PRICE`: a market price or yield (e.g. gold, USDINR, crypto).
  - `PROXY`: an indirect indicator (e.g. open interest, quarterly AIF commitments).
- The triangle always carries its metric type badge, update frequency, last observation date and a stale flag.
- Every record stores source, observation date, download date, provisional or final status, and unit.
- Each domain has a coverage label of High, Medium or Low.

**Recommended stack (all free-tier):**

| Layer | Choice | Reason |
|---|---|---|
| Language | Python (latest stable) | Best ecosystem for data pulls and later modelling |
| Store | SQLite file (one portable DB) | Zero cost and no server. The schema can move to Postgres later. |
| Dashboard | Streamlit | Interactive, Python only, and has a built-in Excel download button |
| Scheduler | GitHub Actions daily cron (confirmed by user; runs without the user's PC) | Free, and it commits or uploads the updated DB |
| Excel export | openpyxl or pandas | History sheet per domain plus a sources and coverage sheet |
| Config | YAML registry of series | Adding a source or asset class means adding a config entry and a small fetcher, not rewriting code |

**On MCP:** MCP is a protocol that lets an AI assistant call tools. It is not a data source or a scheduler. The app does not need it. An MCP server that exposes the database to an AI assistant could be added later as an optional extra.

**Cost:** The MVP runs at zero cost on free tiers. Paid costs only appear if licensed exchange feeds or hosted infrastructure are wanted later.

**Data-source caveat:** The access method for each source (official download, API, or page that blocks automated access) must be verified during implementation, not assumed. NSE in particular restricts automated access. Where a source has no permitted automated route, the fallback is a manual-upload slot (drop in the official CSV or Excel), not fragile scraping. Terms of use are recorded per source in the docs.

## Domain coverage map (verified in sub-task 2, 2026-12-14)

Evidence, quoted terms and per-source detail are in `docs/sources.md`. Route: **AUTO** = permitted automated fetch confirmed, **MANUAL** = user uploads the official file, **NONE** = no usable route found. Coverage labels follow the rule in `config/series.yaml` (High = type-correct, automated, confirmed; Medium = type-correct but manual upload, or automated but price-only or low precision; Low = proxy only, partial, no route, or no data). Where a domain label changed from the initial expectation, the old value is in brackets.

| # | Domain | Verified source(s) and route | Metric type | Frequency | Verified coverage |
|---|---|---|---|---|---|
| 1 | Listed equities | NSE FII/FPI & DII (MANUAL, ToU prohibits automation); NSDL FPI (MANUAL, "reproduction ... strictly prohibited") | FLOW | Daily | **Medium** (was High) |
| 2 | Government bonds | NSDL FPI Debt-FAR route only (MANUAL, partial); CCIL yields (NONE: ToU prohibits automation and copying) | FLOW + PRICE | Daily | **Low** (was Medium-High) |
| 3 | Corporate debt | NSDL FPI debt, all issuers mixed (MANUAL); SEBI Bulletin outstanding bonds, a stock (MANUAL, PDF) | FLOW + LEVEL | Daily/Monthly | **Medium** |
| 4 | Mutual funds | AMFI monthly `.xls` (**AUTO**, confirmed); SIP data (not located) | FLOW + LEVEL | Monthly | **High** (monthly only) |
| 5 | Cash and bank deposits | RBI WSS (MANUAL: files behind a CAPTCHA, robots.txt returns 418) | LEVEL | Weekly/Fortnightly | **Medium** |
| 6 | Gold and silver | Frankfurter XAU/XAG spot (**AUTO**, international not domestic price); AMFI gold ETF flows (**AUTO**) | PRICE + FLOW | Daily/Monthly | **Medium** |
| 7 | Commodities | MCX (NONE: HTTP 403 on every URL) | PRICE | Daily | **Low** (was Medium) |
| 8 | Currency and FX | ECB-derived USD/INR (**AUTO**); RBI forex reserves (MANUAL) | PRICE + LEVEL | Daily/Weekly | **High** |
| 9 | REITs and InvITs | No permitted automated price source; SEBI Bulletin funds raised (MANUAL, PDF) | PRICE/PROXY | Daily/Monthly | **Low** (was Medium) |
| 10 | Real estate | NHB RESIDEX quarterly PDF gives growth rates only, not index levels (MANUAL) | PROXY | Quarterly | **Low** |
| 11 | Farmland and timberland | None reliable | None | None | **Low** |
| 12 | PE and VC | SEBI Bulletin, all-AIF cumulative totals, no category split (MANUAL, PDF) | PROXY | Quarterly | **Low** |
| 13 | Private credit | No Category II / debt-oriented AIF figure found anywhere (NONE) | PROXY | Quarterly | **Low** |
| 14 | Crypto | BTC/USD, Coin Metrics via Frankfurter (**AUTO**, CC BY-NC 4.0) | PRICE | Daily | **Medium** (price only, no real flows) |
| 15 | Art and collectibles | None reliable | None | None | **Low** |

**Net effect:** 4 of 15 domains (4, 6, 8, 14) have at least one confirmed automated series. Of the 23 registry series, 7 are `verified: true` (3 AMFI, gold spot, silver spot, USDINR, BTC/USD). The other 16 are manual-upload, no-route, or unconfirmed. The original "daily, fully automated" aim holds only for prices and the monthly AMFI report.

Domains with Low coverage still appear on the dashboard, greyed out, with the reason shown. This way "most domains" are visible without inventing numbers.

---

## Sub-Tasks

### 1. Project scaffold and data model
- **Intent:** Create the foundation: folder layout, dependencies, the SQLite schema, and the series registry.
- **Expected Outcomes:** A runnable skeleton. An empty DB is created with tables for domains, series, observations and fetch logs. Every observation row can store source, observation date, download date, provisional or final flag, unit, metric type and coverage.
- **Todo List:**
  1. Create the repo structure: `fetchers/`, `db/`, `dashboard/`, `config/`, `docs/`, `tests/`.
  2. Pin the latest stable dependencies. Check each for active maintenance and known vulnerabilities.
  3. Add `.gitignore` (DB files, caches, any local config).
  4. Define the schema: `domain`, `series` (frequency, metric type, unit, source, coverage), `observation` (value, obs_date, download_date, status), `fetch_log`.
  5. Write the YAML series registry covering all 15 domains.
  6. Normalise units to INR crore and ISO dates in one shared module.
- **Relevant Context:** Workspace is empty, so everything is created new. The V2 Excel tracker was not provided. If it is added, its column names and domain order should be mapped into the registry.
- **Status:** [x] done
- **Completion notes (for sub-task 2 and later):**
  - Layout: `fetchers/`, `db/`, `dashboard/` (each with `__init__.py`), `config/`, `docs/`, `tests/`, plus `pytest.ini` (sets `pythonpath = .`). Run tests with `python -m pytest -q`. A local `.venv/` was created (git-ignored). 50 tests pass with `-W error`.
  - `requirements.txt` pins: pandas 3.1.2, PyYAML 6.0.4, requests 2.34.2, streamlit 1.68.0, XlsxWriter 3.3.6, pytest 9.2.0 (PyPI check on 2026-12-14: no known vulnerabilities, recent releases). **openpyxl was deliberately not used** because its last release (3.1.5, 2024-06) is outside the 6-month maintenance window. Sub-task 7 should use pandas + XlsxWriter. A Mend scan in CI is still to be set up (sub-task 8).
  - `.gitignore` covers DB files, `data/`, caches, venvs, `.env*`, local config, `uploads/`, `*.xlsx`.
  - `db/schema.sql`: tables `domain`, `series`, `observation`, `observation_revision`, `fetch_log`. `observation.value` is nullable (NULL = missing, never 0). `UNIQUE (series_id, obs_date)`. Dates are `YYYY-MM-DD` text and CHECK-enforced. A trigger writes to `observation_revision` whenever `value` or `status` changes on an existing row, so revisions are recorded by every write path. Quality statuses (OK/STALE/etc.) are not stored; sub-task 4 computes them.
  - `db/database.py`: `init_db(path)` (idempotent; default `data/capital_flow.db`), `connect()` (foreign keys on), and `upsert_observation(...)`, which uses `ON CONFLICT (series_id, obs_date) DO UPDATE`. Fetchers should use it. Parameterised SQL only.
  - `db/normalize.py`: `parse_number` (handles `1,23,456.78`, `(250.5)` as negative, `-`/`NA`/blank as `None`), `to_inr_crore(raw, unit)` (units INR, INR_LAKH, INR_MILLION, INR_BILLION, INR_CRORE), `to_iso_date` (explicit format allow-list, day-first for numeric dates; unparseable raises `ValueError`), `today_iso()`. Non-INR units (PERCENT, INDEX_POINTS, USD, USD_MILLION, USD_BILLION, COUNT) are valid registry units, are not converted, and are stored as-is.
  - `config/series.yaml`: 15 domains in plan order (`display_order` 1 to 15), 23 series. Each series has `verified: false`. Sub-task 2 should set it to `true` and correct source, frequency and coverage per series. `source: TBD (sub-task 2)` marks the price series (gold, silver, USDINR, REIT, BTC) whose source is still to be chosen. Domains 11 (Farmland) and 15 (Art) have `series: []` and Low coverage, so the dashboard shows them as "No data". Exactly one series per domain has `is_primary: true`.
  - `db/registry.py`: `load_registry()` validates the YAML (allowed frequencies, metric types, coverage, units, one primary per domain). `sync_registry(conn, registry)` upserts domains and series without touching observations.
  - Domain coverage in the registry is the domain-level label from the plan (e.g. Government bonds = Medium, as the plan says "Medium-High"). Series-level coverage can differ from the domain label (e.g. SEBI monthly corporate bonds = Low).
  - Not done, by design: fetchers, dashboard, Excel export, GitHub Actions workflow.

### 2. Source verification
- **Intent:** Confirm, source by source, what can be fetched legitimately and automatically before any fetcher is written.
- **Expected Outcomes:** A table in `docs/` listing, for each source, the URL and format, the access method (download, API or manual upload), terms-of-use notes, frequency and the exact fields available. The coverage map above is updated with verified findings.
- **Todo List:**
  1. Check NSE FII/DII, NSDL FPI, AMFI, RBI, CCIL, SEBI, MCX and NHB for official downloadable or API routes.
  2. Check the terms of use and robots/automation restrictions for each.
  3. Choose a price source for gold, silver, USDINR and crypto, and record its terms.
  4. Mark sources that need the manual-upload fallback.
  5. Set the final coverage labels.
- **Relevant Context:** Outcome drives sub-task 3. Do not scrape sources whose terms prohibit it.
- **Status:** [x] done
- **Completion notes (for sub-task 3 and later):**
  - Deliverables: `docs/sources.md` (per-source tables, quoted terms, verification date 2026-12-14), updated `config/series.yaml` (new `url` and `access` keys per series, final coverage labels, `verified` flags), and the coverage map above. No `.xlsx` V2 tracker was present, so no tracker mapping was done. When it is added, map it to the registry and record the result in `docs/`.
  - **Not tested anywhere: GitHub Actions (cloud IP) reachability.** All checks ran from a home Windows machine. Sub-task 3 must test every `AUTOMATED` source from a real Actions run before relying on it.
  - **Registry changes (series codes changed, so sub-task 3 must use the new codes).** `GSEC_FPI_NET_NSDL` is now `GSEC_FPI_FAR_NET_NSDL`. `CORPDEBT_FPI_NET_NSDL` is now `FPI_DEBT_NET_NSDL`. `CORPDEBT_SEBI_MONTHLY` is now `CORPBOND_OUTSTANDING_SEBI` (LEVEL, not FLOW). `GOLD_PRICE_INR` and `SILVER_PRICE_INR` are now `GOLD_SPOT_INR_OZ` and `SILVER_SPOT_INR_OZ` (per troy ounce, international). `REIT_INVIT_SEBI_Q` is now `REIT_INVIT_FUNDS_SEBI_M` (monthly). `AIF_CAT_I_II_COMMITMENTS` is now `AIF_COMMITMENTS_SEBI_Q` (all AIF categories). `BTC_INR_PRICE` is now `BTC_USD_PRICE`. `EQ_FII_NET_NSE` and `EQ_DII_NET_NSE` keep their codes (a test uses one) but are NSE + BSE + MSEI combined. Domain labels changed: Listed equities High to Medium; Government bonds to Low; Commodities to Low; REITs and InvITs to Low. 23 series in total.
  - **Existing test change needed.** `tests/test_registry.py::test_all_series_unverified_for_now` asserts every series is `verified: False`, which is no longer true. This sub-task changed it to a check that `verified` is a bool and that every verified series has `access: AUTOMATED`. It was not an unrelated cleanup.
  - **Fetchers that are feasible, in priority order:**
    1. **AMFI monthly report** (`MF_NET_FLOW_TOTAL`, `MF_AUM_TOTAL`, `GOLD_ETF_NET_FLOW`). Direct `.xls` at `https://portal.amfiindia.com/spages/am<mon><year>repo.xls`, confirmed. Needs an `.xls` reader. `xlrd` 2.0.2 was last released 2025-06-14, which is outside the project's 6-month maintenance rule, so it should not be added without a decision. `python-calamine` 0.10.0 (released 2026-11-27) read the file correctly in a scratch environment and is the candidate, but its licence was not checked and it was not added to `requirements.txt`. Locate rows by label ("Grand Total", "Gold ETF"), not position. Terms: personal and non-commercial use only; store only the series, not the whole file.
    2. **USDINR** from the ECB. `eurofxref-hist.zip` has the full history, `eurofxref-daily.xml` the latest. Compute EUR/INR divided by EUR/USD. Treat `N/A` as missing. Cite the ECB wherever shown.
    3. **Gold, silver and BTC/USD** from Frankfurter (`https://api.frankfurter.dev/v2/rates`). Pin `providers=cm` for BTC. Drop weekend rows for metals (carried-forward). Cache, make few calls, and treat as best effort (no published terms or SLA; it is an unpaid third-party API). Coin Metrics data is CC BY-NC 4.0.
  - **Need the manual-upload loader (no permitted automated route):** NSE FII/DII, NSDL FPI (three series), RBI deposits and forex reserves, SEBI bulletin series (PDF), NHB RESIDEX, REIT/InvIT prices. Parse real files supplied by the user. **Field layouts were not confirmed for NSE, RBI, SEBI annexures or the NSDL export**, so the loader should be built against sample files and fail loudly on unrecognised columns. Do not guess unit conversions: SEBI quotes lakh crore (1 lakh crore = 100,000 crore); NSDL writes negatives in brackets (`db/normalize.parse_number` already handles that).
  - **No route at all:** CCIL yields (terms forbid scraping and copying non-downloadable content), MCX (HTTP 403), AMFI SIP (file not located), SEBI category-wise AIF (not published in the bulletin). These series stay "No data". Do not scrape them.
  - **Low-cost ways to improve coverage later (decisions for the user, not done):** ask NSE, NSDL and CCIL for written permission or a licensed feed; subscribe to the IBJA API for domestic gold and silver; pick a specific REIT/InvIT and a permitted source for it; evaluate the CCIL Data & Statistics User Guide, the SEBI terms and the RESIDEX Disclaimer, none of which were read.
  - **Semantics to preserve in sub-tasks 4 to 6.** The latest NSDL day is provisional (mark `status=provisional`). AIF commitments are a cumulative stock, so a quarterly change must be computed. Gold and silver here are international spot, not the Indian price, so label them as such. The `access` key in the registry is not stored in the DB schema, so sub-task 3 must either add a column or read it from YAML.

### 3. Fetchers and ingestion pipeline
- **Intent:** Pull the data automatically and load it into the history database.
- **Expected Outcomes:** One command runs all fetchers. New observations are inserted. Re-runs are idempotent and never double-count. Failures are logged and do not stop other fetchers.
- **Todo List:**
  1. Define a common fetcher interface (fetch, parse, validate, return observations).
  2. Implement fetchers for the domains verified as feasible, highest coverage first (FII/DII, FPI, AMFI, RBI, prices).
  3. Add a manual-upload loader for sources without automated access.
  4. Add HTTPS-only requests with timeouts and retries.
  5. Upsert by (series, observation date), recording revisions when a value changes.
  6. Write results and errors to `fetch_log`.
- **Relevant Context:** Registry from sub-task 1. Source decisions from sub-task 2. Overlap rule: NSE FII/DII and NSDL FPI both describe foreign flows, so they stay as separate series and are never summed together.
- **User decision (Option A):** Build automatic fetchers (AMFI, USD/INR, gold, silver, BTC) plus a manual-upload loader for NSE, NSDL, RBI and SEBI files. The user will supply sample files. Until real samples are in the workspace, build the loader framework (drop-folder, parser interface, fail-loudly on unrecognised columns) and parsers only for files that are actually present. Do not guess layouts. Do not scrape NSE, NSDL, RBI, CCIL or MCX. Before adding an `.xls` reader, check the licence and maintenance of `python-calamine` and record the decision.
- **Status:** [x] done
- **Completion notes (for sub-task 4 and later):**
  - **Run it:** `.venv\Scripts\python.exe -m fetchers.run` (options `--db`, `--only <name part>`, `--no-uploads`). Exit code 0 = all sources succeeded or were skipped, 1 = a source FAILED or was PARTIAL. 105 tests pass with `python -m pytest -q -W error`; all HTTP in tests is mocked.
  - **Code layout:** `fetchers/base.py` (interface: `fetch` → `parse` → `validate` → `Observation`s; error types), `fetchers/http.py` (HTTPS only, (10 s, 30 s) timeouts, 3 attempts with 2 s/4 s backoff on 429/5xx/connection errors, 1 s minimum gap, 25 MB cap, User-Agent `CapitalFlowMonitor/0.1 (personal, non-commercial research tool)`, https-only redirects), `fetchers/store.py` (writes via `db.database.upsert_observation`, one transaction per source, `fetch_log`), `fetchers/run.py` (runner), `fetchers/amfi.py`, `fetchers/ecb.py`, `fetchers/frankfurter.py`, `fetchers/tables.py` (`.xls`/`.xlsx`/CSV reader), `fetchers/uploads.py` (manual-upload framework).
  - **Failure isolation and `fetch_log`:** one row per source per run: `SUCCESS`, `PARTIAL` (some data stored, some of the source failed), `FAILED` or `SKIPPED`, with rows fetched, inserted and updated, and a short generic error message (no URLs with tokens, no stack traces). A `PARTIAL` or `FAILED` source never stops the others. `fetch_log.series_id` is NULL (source-level rows). A fetcher runs only if the registry marks all its series `AUTOMATED`; otherwise it is logged `SKIPPED`.
  - **The `access` key (open note from sub-task 2) is resolved by reading it from the YAML,** via `db.registry.series_access()`. No DB column was added, because `access` is how a series is obtained, not data. A test asserts that the fetchers' series are exactly the registry's `AUTOMATED` series.
  - **`.xls` reader decision:** `python-calamine==0.10.0` (MIT, released 2026-11-27, no dependencies, no known vulnerabilities, wheels for all platforms) is added to `requirements.txt`. `xlrd` is not used. Evidence is in `docs/dependencies.md`.
  - **AMFI worksheet and header variation:** the worksheet name is **not stable**. Nov and Aug 2026 use `MCR_MonthlyReport`, Jul 2026 uses `MCR`, Jun 2026 uses `MCR Monthly Report`. The fetcher selects the worksheet by the complete `Scheme Name`, `Net Inflow` and `Net AUM` header, detects the scheme-label column dynamically, then locates `Grand Total` and `Gold ETF` by label. It checks that the "as on" date equals the requested month-end and that units say "INR in crore". A month that fails is retried on the next run.
  - **Actions AMFI failure (2026-12-18):** user-triggered run #2 received a readable workbook, but the prior parser reported `scheme table sheet not found exactly once`; ECB and Frankfurter succeeded. The parser now tolerates a shifted scheme-label column and partial `Scheme Name` headers on a secondary sheet. Synthetic tests pass; the live layout needs confirmation by the next Actions run.
  - **Idempotency:** `UNIQUE (series_id, obs_date)` plus the upsert. A live re-run stored 0 new and 0 changed rows. A changed value or status is updated and the schema trigger writes `observation_revision`. Unchanged rows are not counted as updated.
  - **Missing is NULL:** ECB `N/A` in either currency column stores NULL (none occurred in the stored window, so this is covered by tests only). A null rate from Frankfurter stores NULL. No stored row has value 0. Days with no source row (ECB weekends and holidays) are absent, not carried forward.
  - **Status:** AMFI rows are `final`. ECB rows are `final`. Frankfurter rows dated today are `provisional` (a later run overwrites them). `download_date` is the run date (UTC).
  - **Manual uploads:** drop-folder `uploads/` (created, git-ignored). `fetchers/uploads.py` has the parser interface (`matches`, `parse`), exact-header and exact-unit checks (`require_header`, `require_unit`), and file-to-parser matching: no match or two matches fails the file. A failed file stores nothing and is logged `FAILED`; other files still load. **`PARSERS` is empty.** No real NSE, NSDL, RBI or SEBI sample file exists in the workspace (checked 2026-12-14), so no parser was written and no layout was guessed. The framework is tested with a clearly labelled synthetic parser and files. Parsers still waiting for real samples are listed in `docs/uploads.md`.
  - **Live run (2026-12-14, home Windows machine, into `data/capital_flow.db`):** 1,159 observations, 0 revisions, 0 zero values, 0 weekend metal rows. Request count was small: AMFI 6 + 2 retries, ECB 1, Frankfurter 3 per run (two full runs). What is stored, with the latest observation date and the latest stored value (for sub-task 4):

    | Series | Rows | First | Latest obs date | Latest value | Status |
    |---|---|---|---|---|---|
    | MF_NET_FLOW_TOTAL | 6 | 2026-06-30 | 2026-11-30 | -4,178.72 crore | final |
    | MF_AUM_TOTAL | 6 | 2026-06-30 | 2026-11-30 | 8,888,835.32 crore | final |
    | GOLD_ETF_NET_FLOW | 6 | 2026-06-30 | 2026-11-30 | 9,076.77 crore | final |
    | USDINR | 254 | 2025-12-15 | 2026-12-11 | 92.425 | final |
    | GOLD_SPOT_INR_OZ | 261 | 2025-12-15 | 2026-12-14 | 343,183 INR/oz | provisional |
    | SILVER_SPOT_INR_OZ | 261 | 2025-12-15 | 2026-12-14 | 4,052.31 INR/oz | provisional |
    | BTC_USD_PRICE | 365 | 2025-12-14 | 2026-12-13 | 47,662.06 USD | final |

    The AMFI values match the figures recorded in sub-task 2 (Grand Total -4,178.72, AUM 8,888,835.32, Gold ETF 9,076.77) and the USDINR value matches the 92.42 cross-check. The first AMFI run was `PARTIAL` (June and July were rejected because of the sheet names above), which is what led to the fix. The retry stored them, so the log shows that history.
  - **Known gaps for sub-task 4:**
    - 16 of the 23 registry series have no data at all: all `MANUAL_UPLOAD` and `NONE` series. Domains 1, 2, 3, 5, 7, 9 to 13 and the FOREX_RESERVES series show "No data". The dashboard must not treat them as errors.
    - MF_SIP_INFLOW is empty (source file not located).
    - AMFI history covers only the last 6 months (a deliberate cap of 6 requests per run). Older months can be backfilled by raising `MAX_MONTHS_PER_RUN`, one run at a time. Previous months' files were not checked for sheet-name or row-label changes.
    - USDINR's latest date (Fri 2026-12-11) is behind the others because the ECB publishes once a business day; Saturday and Sunday are absent by design. BTC's latest is the day before (Coin Metrics had not published 12-14). Staleness rules must use the series frequency and a business-day or weekend allowance, not a plain "yesterday".
    - Gold and silver for today are `provisional`. Gold and silver are international spot, not Indian prices.
    - **GitHub Actions (cloud IP) reachability is still untested for every source.** The live run was from a home IP only. Sub-task 8 must test it before relying on any source.
    - The Frankfurter dependency has no published terms or SLA (unchanged from sub-task 2). Coin Metrics BTC data is CC BY-NC 4.0 and the ECB must be cited wherever USDINR is shown.
    - `status` and `source` for AMFI come from the registry (`series.source`), not the file name.
    - No validation yet that a value is plausible (outliers, unit jumps). That is sub-task 4. Only structural checks exist (known series, ISO date, not in the future, finite, known unit and status, no duplicates, unit equals the registry unit).

### 4. Validation and data-quality checks
- **Intent:** Make sure bad, stale or inconsistent data is flagged and not silently shown.
- **Expected Outcomes:** Each series gets a quality status: OK, STALE (past its expected update window), MISSING, REVISED or SUSPECT (e.g. an outlier or unit mismatch). The dashboard and export both carry this status.
- **Todo List:**
  1. Compute staleness from each series' frequency.
  2. Detect missing dates and gaps.
  3. Flag outliers and unit or scale jumps.
  4. Flag revisions to previously stored values.
  5. Add unit tests with sample data.
- **Relevant Context:** Staleness rules depend on the frequency set in the registry.
- **Status:** [x] done (2026-12-18)
- **Completion notes:**
  - `db/quality.py` computes `OK`, `STALE`, `MISSING`, `GAPS`, `REVISED` or `SUSPECT` with reasons. The status is derived at read time and is never stored; observations are not changed or discarded.
  - Existing stale windows in `dashboard/indicators.py` are reused. Gaps follow series frequency: BTC expects every calendar day; other daily series count weekdays and tolerate up to two missed sessions; weekly and fortnightly use 14/28-day gaps; monthly and quarterly check missing periods. Source-specific holiday calendars are not available, so the two-session tolerance can hide genuine gaps.
  - Explicit thresholds in `db/quality.py`: >50% non-FLOW move, 100x scale change for any metric, and >8 scaled MADs after at least eight baseline changes. Unit mismatches use the registry-synced DB unit; revisions are counted from `observation_revision`.
  - `dashboard/data.py` reads revision and unit facts only. Summary, series details and coverage/health show quality status; Excel `History` includes `quality_status` and `Metadata` includes status and reasons. Quality uses the full series history even when an export date filter is applied.
  - Synthetic tests cover missing values, cadence gaps, stale data, revisions, unit errors, relative moves, scale jumps, MAD outliers and separate NSE/NSDL series. Dashboard/export regression tests verify the quality columns and that overlapping flows are not summed.
  - Full suite: 217 passed with `-W error`. A real-history quality report was not run because `data/capital_flow.db` is absent from this checkout.

### 5. Change-indicator logic (green and red triangles)
- **Intent:** Produce the up and down signal for each domain in a way that is honest about what is being compared.
- **Expected Outcomes:** For each series, the latest value is compared with the previous published value. The result is ▲ green (increase), ▼ red (decrease), or a grey dash (no data or no previous value). The change amount and percentage, the metric type badge and the last observation date are shown with it.
- **Todo List:**
  1. Compute latest vs previous for each series, at its own frequency.
  2. Roll up multiple series into one row per domain, showing the primary series with its sub-series visible.
  3. For `LEVEL`, `PRICE` and `PROXY` metrics, label the change as such (e.g. "price up"), not as an inflow.
  4. Mark stale series with a visible "stale" tag so an old change is not read as today's.
  5. Treat net outflow in a `FLOW` series as red even when the amount is positive in a different sign convention. Fix the sign convention once, in one place.
- **Relevant Context:** Metric types and frequencies from the registry. Quality status from sub-task 4.
- **Status:** [x] done
- **Completion notes:**
  - **Module:** `dashboard/indicators.py` (pure Python, no Streamlit, DB or network). `compute_indicator(meta, points, today)` for one series, `build_domain_rows(domains, series, points_by_code, today)` for the 15-row roll-up. 41 tests in `tests/test_indicators.py`.
  - **Rule:** latest published value vs the previous published value of the same series, at its own frequency (a NULL row is skipped, never read as 0). Result `UP`, `DOWN`, `FLAT`, `NO_PREVIOUS` (one value) or `NO_DATA`. Change amount always shown; percent is `None` with a note when the previous value is zero or negative (no divide-by-zero).
  - **Metric-type honesty:** FLOW is worded "more inflow / less outflow" or "less inflow / more outflow". LEVEL, PRICE and PROXY are worded "level up", "price down", "proxy up" and never mention flow (tested).
  - **FLOW sign convention, in one place:** `flow_sign()`. Stored FLOW values are positive for net inflow and negative for net outflow (AMFI and NSE/NSDL already follow this); a loader for a source with the opposite sign must flip it before storing. The sign of the latest value ("Net inflow" / "Net outflow") is a separate field from the direction of the change, so a shrinking outflow shows ▲ with "Net outflow".
  - **Roll-up:** one row per domain by `display_order`, driven by the `is_primary` series, with every series kept in `DomainRow.series`. Farmland and Art (no series) and series with no data are grey with "No data" and a reason (manual upload needed / no permitted route / not fetched yet). Low-coverage domains are greyed even with data.
  - **Stale flag:** see the note under sub-task 4 for exactly what it does and does not cover. Provisional latest values are labelled `provisional`.
  - **Behaviour to be aware of:** a daily series is "stale" after 5 days, so a single missed weekend plus a holiday does not trigger it. A date in the future is never stale.

### 6. Dashboard
- **Intent:** Show all domains at a glance and let the user explore history.
- **Expected Outcomes:** A Streamlit app, bound to 127.0.0.1, with:
  - A summary table of all 15 domains: latest value, ▲/▼ indicator, change, metric type, frequency, last updated, coverage label, quality status.
  - A detail view per domain with a history chart and a selectable date range.
  - A FPI vs DII view and a mutual fund category view.
  - A data coverage panel and a "last pipeline run" status.
- **Todo List:**
  1. Build the summary table with coloured triangles and grey Low-coverage rows.
  2. Build the per-domain history charts.
  3. Build the FPI vs DII and mutual fund views.
  4. Build the coverage and data-health panel.
  5. Read from the DB only (no fetching in the UI).
- **Relevant Context:** Reads the tables from sub-task 1 and the indicator logic from sub-task 5.
- **Status:** [x] done
- **Completion notes:**
  - **Run:** `.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1` then open http://127.0.0.1:8501. Verified: process listens on `127.0.0.1:8501` only, `GET /` returns 200, `/_stcore/health` returns `ok`, and the Streamlit log has no errors. **Not visually checked:** no browser or screenshot tool was available. The page was rendered headlessly with Streamlit's `AppTest` (no exceptions, 6 tabs, 1 download button, the summary table values below), which proves the script runs and what the table contains, not how it looks.
  - **Files:** `dashboard/app.py` (Streamlit layout only), `dashboard/data.py` (read-only DB and registry loading), `dashboard/display.py` (formatting and tables), `dashboard/terms.py` (attribution text), `dashboard/indicators.py`. Tests: `tests/test_dashboard_data.py` (data loading and table content, not rendering).
  - **Read-only:** the DB is opened with `mode=ro` and nothing is fetched in the UI. A missing, non-SQLite, table-less or empty DB still shows all 15 domains as "No data" with a warning (tested).
  - **Tabs:** Summary (15 domains with triangle, latest value and unit, change, percent, type, frequency, last observation, coverage, stale and provisional flags, source, reason; the triangle-meaning note is always visible), Domain detail (per-series history chart with a date range, notes, source, terms), Mutual funds, FPI vs DII, Coverage and health, Export.
  - **Attribution shown:** ECB for USDINR, Coin Metrics CC BY-NC 4.0 for BTC, gold and silver labelled international spot and not Indian prices, AMFI personal non-commercial terms.
  - **FPI vs DII** shows "No data - waiting for NSE/NSDL upload" while all three series are empty. They are shown side by side and never summed.
  - **No unsafe HTML:** `unsafe_allow_html` is not used anywhere. Tables use text cells, and the few markdown headings and captions pass database or YAML text through `escape_md`.
  - **Limits worth knowing:** coloured cells use the pandas Styler, which needs `jinja2` (a transitive dependency of Streamlit, 3.1.6, last released 2025-03-05, so outside the 6-month window; recorded in `docs/dependencies.md`). Charts are Streamlit's built-in ones (FLOW as bars, others as lines). `st.dataframe` colours may look different in dark mode.
  - **Real-data observation:** MF_NET_FLOW_TOTAL shows a large swing (the previous stored month is a large positive number, latest is -4,178.72 crore, so about -102%). That is what AMFI's Grand Total reports; it includes liquid and overnight funds (see the series notes), so it should not be read as a retail flow. Nothing was altered.

### 7. Excel export of historical records
- **Intent:** Let the user download the full history as Excel.
- **Expected Outcomes:** A download button in the dashboard produces an `.xlsx` with one sheet per domain (or one combined long-format sheet), plus a sheet with sources, coverage labels, metric types and quality flags. Missing values are left blank, not zero.
- **Todo List:**
  1. Build the export function.
  2. Add the metadata sheet.
  3. Add date-range and domain filters to the export.
  4. Wire it to the dashboard button.
- **Relevant Context:** Same DB as the dashboard.
- **Status:** [x] done
- **Completion notes:**
  - **Module:** `dashboard/export.py`, `export_workbook(conn, start=, end=, domain_codes=, now=)` returns `.xlsx` bytes (pandas + XlsxWriter; openpyxl not used). The dashboard's Export tab has the date-range and domain filters and an `st.download_button`.
  - **Sheets:** `History` (long format: series_code, domain, date, value, unit, metric_type, status, source, download_date) and `Metadata` (one row per series in scope, including series with no data: source, URL, frequency, coverage, metric type, unit, notes, terms/attribution, verified, observations exported, export timestamp). One sheet per domain was not built; the long sheet filtered by domain does the same job.
  - **Missing is blank:** NULL values are exported as blank cells with no cell element at all, never 0 (checked in the file XML and by reading it back).
  - **Formula injection:** any text starting `=`, `+`, `-`, `@`, tab or carriage return gets a leading apostrophe, and XlsxWriter is configured with `strings_to_formulas` and `strings_to_urls` off. Tests assert no `<f>` formula element exists in a hostile workbook. Side effect: a text value that really starts with `-` (none exist today) would show with a leading apostrophe.
  - **Not included:** a quality-status column (sub-task 4 is pending).
  - 35 tests across `tests/test_export.py` and `tests/test_dashboard_data.py` read the workbook back (python-calamine) and compare it with the DB, check blanks, both filters, bad dates and hostile text.
  - **Run tests:** `.venv\Scripts\python.exe -m pytest -q -W error` gives 181 passed.
  - **Real data on 2026-12-14 (summary table):** **real data** for Mutual funds (AMFI), Gold and silver (international spot), Currency and FX (ECB USD/INR) and Crypto (BTC/USD). **"No data"** for the other 11 domains: Listed equities, Government bonds, Corporate debt, Cash and bank deposits, Commodities, REITs and InvITs, Real estate, Farmland and timberland, Private equity and venture capital, Private credit, Art and collectibles. 7 of 23 series have data; 16 do not.
  - **Still outstanding:** manual-upload parsers need real NSE, NSDL, RBI and SEBI samples; the historical database is absent from this checkout. See the later completion notes for data-quality, automation and documentation status.

### 8. Daily automation
- **Intent:** Make the update run every day without manual work.
- **Expected Outcomes:** A scheduled job runs the pipeline daily, updates the DB, and records the outcome. A failed source shows up as stale on the dashboard.
- **Todo List:**
  1. Add a GitHub Actions workflow with a daily cron (user decision: GitHub Actions only; no local Task Scheduler).
  2. Persist the updated DB between runs.
  3. Keep any credentials in environment variables or repository secrets, never in code.
  4. Optional: if a container is used, base it on a minimal Red Hat UBI image and run as non-root.
- **Relevant Context:** The pipeline entry point from sub-task 3.
- **Firm rule (user decision 2026-12-15): the data sources are contacted only from GitHub Actions, never from the user's device.** Already implemented before this sub-task:
  - `fetchers/guard.py`: `require_network()` is called first in `HttpClient.get`, the only place that makes requests. It allows a request only when `GITHUB_ACTIONS == "true"` and `RUNNER_ENVIRONMENT == "github-hosted"`. A self-hosted runner on a personal device is also blocked. There is no override setting.
  - `python -m fetchers.run` off a runner prints a notice, runs no automatic fetcher, logs nothing as FAILED, and exits 0. It still loads files from `uploads/`, which need no network.
  - `.streamlit/config.toml` turns off Streamlit usage statistics.
  - `tests/test_guard.py` covers the guard. Tests use fake sessions and never touch the network. `tests/test_http.py` sets the runner environment variables to exercise `HttpClient`. 194 tests pass.
  - The workflow must use `runs-on: ubuntu-latest` (or another GitHub-hosted label), never `self-hosted`, or the guard will block it.
  - How the updated database gets from the runner to the user (commit, release asset or artifact) must be chosen in this sub-task. Pulling that file to the device is a download from GitHub, not a call to the data sources, but check it against the firm's wording.
  - Limits of the guard: it stops accidental use. It does not stop someone who edits the code or sets the two variables by hand.
  - The 2026-12-14 runs in sub-tasks 2 and 3 did contact ECB, Frankfurter/Coin Metrics and AMFI from this device, and the stored values came from them. No live fetch has been run since the rule.

- **Status:** [x] done (2026-12-18; first live Actions run still pending)
- **Completion notes:**
  - `.github/workflows/daily-update.yml` schedules at 11:30 UTC (17:00 India Standard Time), also supports `workflow_dispatch`, and uses `ubuntu-latest`, Python 3.12, a 30-minute timeout, serialized runs and `contents: write` only.
  - Workflow order is install pinned requirements, run the full tests, restore the SQLite file from the `data` branch, run `python -m fetchers.run`, write the updated database to that branch, then upload a 90-day artifact. Source failures or partial results do not prevent successful data from being published; the job fails afterward to make the source problem visible.
  - Database persistence is separate from the source branch. `.gitignore` continues to exclude local `data/` and database files. The artifact is the convenient download for the local dashboard; see `docs/automation.md` for exact steps and the device-download caveat.
  - `tests/test_workflow.py` parses the YAML and checks runner, permissions, schedule, test-before-fetch ordering and Node 24-compatible action majors (`checkout@v7`, `setup-python@v7`, `upload-artifact@v7`). User-triggered run #2 completed persistence/artifact upload; ECB and Frankfurter succeeded, AMFI parsing failed. The revised parser awaits the next Actions run. Major tags are used rather than immutable SHAs.
  - Only registry series marked `AUTOMATED` are called. GitHub Actions does not override source terms: NSE/NSDL/CCIL restrictions, RBI CAPTCHA and MCX denial remain in force.

### 9. Documentation
- **Intent:** Explain where the data comes from, how indicators are calculated, and what the system cannot tell you.
- **Expected Outcomes:** `docs/` contains the source list with terms, the metric type definitions, the triangle logic, the coverage labels, a "how to add a source" guide, and a limitations section (e.g. price rise is not inflow; missing is not zero).
- **Todo List:**
  1. Write the sources and terms document from sub-task 2.
  2. Write the indicator and quality-check explanations.
  3. Write the limitations section.
  4. Write the run and deploy instructions.
- **Relevant Context:** All previous sub-tasks.
- **Status:** [x] done (2026-12-18)
- **Completion notes:**
  - Added `README.md` covering all 15 domains and current routes, metric and triangle semantics, coverage meanings, local setup, network guard and project limitations.
  - Added `docs/data-quality.md`, `docs/automation.md` and `docs/operations.md` for quality thresholds, Actions persistence/download, adding automated sources and writing upload parsers. Existing `docs/sources.md`, `docs/uploads.md` and `docs/dependencies.md` remain the detailed source, parser and dependency references.
  - Local Markdown links were checked. No source was fetched during documentation work; a later user-triggered Actions run contacted only registry-approved automated sources.

---

## Later phases (not part of this plan's implementation)
- Weighted scoring and 1 to 15 ranking (40/20/20/10/10, calibrated on history).
- Alerts and notifications.
- Predictive engine for 5, 20 and 60 trading days with out-of-sample backtesting, only after enough history has accumulated.
