# India Capital Flow Monitor

A dashboard that runs locally or can be deployed publicly, for tracking market and capital-flow indicators across 15 investment domains. It stores observations in SQLite, compares each series with its previous published value, and exports history to Excel.

## Coverage

Automated routes are configured for four domains. The local database is not included in this checkout, so the dashboard may show `No data` until a database is downloaded from an Actions run or built from permitted inputs.

| # | Domain | Route and current data scope |
|---|---|---|
| 1 | Listed equities | No automated route; NSE and NSDL files require manual upload and parser samples. |
| 2 | Government bonds | NSDL FAR file is manual and partial; CCIL route is unavailable under its terms. |
| 3 | Corporate debt | NSDL debt and SEBI bulletin routes are manual; measures are partial or stock values. |
| 4 | Mutual funds | AMFI monthly flow and AUM reports are automated; SIP data was not located. |
| 5 | Cash and bank deposits | RBI WSS file is manual; automation is blocked by a human-verification challenge. |
| 6 | Gold and silver | International spot prices are automated; AMFI gold ETF flow is monthly. |
| 7 | Commodities | No permitted source route verified. |
| 8 | Currency and FX | ECB-derived USD/INR is automated; RBI reserves require manual upload. |
| 9 | REITs and InvITs | SEBI funds-raised figures are manual; no permitted price route verified. |
| 10 | Real estate | NHB quarterly release is manual and gives growth rates, not index levels. |
| 11 | Farmland and timberland | No reliable source verified. |
| 12 | Private equity and venture capital | SEBI all-AIF totals are a manual proxy; category splits were not found. |
| 13 | Private credit | No category-specific permitted source verified. |
| 14 | Crypto | BTC/USD price is automated; no capital-flow measure is provided. |
| 15 | Art and collectibles | No reliable source verified. |

See [the source verification report](docs/sources.md) and [manual upload guide](docs/uploads.md) for evidence, terms and parser status.

## Important interpretation rules

- Missing values remain NULL or absent; they are never treated as zero.
- `FLOW` is a reported net inflow or outflow. `LEVEL` is a balance, `PRICE` is a market price, and `PROXY` is indirect evidence. A rising price or AUM is not described as an inflow.
- The triangle compares the latest finite published value with the previous finite value from the same series. Green means the value rose, red means it fell, and a grey dash means there is no data or no comparison value. Its wording follows the metric type; a price increase is labelled as a price increase.
- NSE FII/DII and NSDL FPI overlap and are kept separate; they are never added together.
- Coverage `High` means confirmed, type-correct automated data at the expected frequency; `Medium` means manual data or lower-precision automated data; `Low` means proxy, partial coverage, no route or no data.
- Gold and silver are international spot prices, not Indian domestic prices. AMFI Grand Total includes liquid and overnight funds. USD/INR is derived from ECB reference rates, not an RBI rate.
- Quality checks flag data for review; they do not discard or alter observations.

## Run locally

Python 3.12 is the project runtime. In PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q -W error
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501`. Local mode reads `data/capital_flow.db` and does not contact financial data sources. The database is intentionally excluded from the source branch. Hosted mode downloads the database only from the private GitHub `data` branch; see [hosted deployment](docs/deployment.md).

## Data updates

The only automatic source requests are made by the GitHub-hosted runner in [the daily workflow](.github/workflows/daily-update.yml). It runs after Indian market close, tests first, and fetches only series marked `AUTOMATED` in `config/series.yaml`. The `fetchers/guard.py` network guard requires `GITHUB_ACTIONS=true` and `RUNNER_ENVIRONMENT=github-hosted`; it prevents accidental off-runner requests but is not a defense against someone deliberately changing the code or environment.

Running on Actions does not override a source's terms or access controls. NSE, NSDL and CCIL routes with restrictions are not scraped or bypassed; RBI's CAPTCHA and MCX's access denial are not bypassed either. These series need written permission, a licensed route, or an allowed manual file. The workflow preserves the SQLite database on the `data` branch and attaches a 90-day downloadable artifact to each run. See [automation and database retrieval](docs/automation.md).

The 2026-12-18 Actions run confirmed cloud-runner access to ECB and Frankfurter. AMFI returned a readable report but needed a parser correction; see the latest run notes in [sources.md](docs/sources.md). The hosted app retrieves the latest stored database from GitHub and does not contact those data sources itself.

## Project guides

- [Data quality rules](docs/data-quality.md)
- [Automation and database retrieval](docs/automation.md)
- [Hosted deployment](docs/deployment.md)
- [Adding a source or upload parser](docs/operations.md)
- [Source verification and terms](docs/sources.md)
- [Manual upload framework](docs/uploads.md)
- [Dependency decisions](docs/dependencies.md)

Weighted scoring, alerts and predictive modelling are deferred. See [the project plan](india-capital-flow-monitor-plan.md) for scope and progress.