# Adding Data

## Automated source

Only add an automated fetcher when a permitted, scriptable route and its terms have been verified. GitHub Actions does not make restricted access permissible.

1. Add the source URL, format, fields, units, frequency, terms and verification date to `docs/sources.md`.
2. Add or update the series in `config/series.yaml`. Use `access: AUTOMATED` only after confirming the route is allowed; otherwise use `MANUAL_UPLOAD` or `NONE`.
3. Implement a `Fetcher` in `fetchers/`, use the shared `HttpClient`, and return typed observations. Do not call `requests` directly. Keep request volume low, handle missing values as `None`, and validate the source unit and date.
4. Register the fetcher in `fetchers/run.py`. The runner and guard prevent an off-runner automatic fetch; the fetcher registry tests should ensure each automated series has exactly one route.
5. Add mocked response fixtures and tests for parsing, missing values, units, dates, status and failure isolation. Never add tests that contact the live source.

## Manual upload parser

Add a parser only after a real, permitted sample file has been supplied. Follow [uploads.md](uploads.md): match exact headers and units, fail loudly on an unknown layout, preserve `None` for blank data, set provisional/final status correctly, and use `db.normalize` for dates and numbers. Add synthetic fixtures for tests; do not commit a source file unless its terms permit redistribution.

The current upload parser registry is empty. NSE, NSDL, RBI and SEBI parser layouts still need real examples. Do not infer their columns or units. A local `python -m fetchers.run` invocation outside Actions blocks network fetchers but can process files in `uploads/`.

## Series semantics and overlap

Use the existing metric types: `FLOW`, `LEVEL`, `PRICE` and `PROXY`. Do not label a balance, AUM change or price move as capital flow. Store positive and negative flow using the shared convention in `dashboard/indicators.py`: positive is net inflow; negative is net outflow. Convert a source's opposite convention before storing.

NSE FII/FPI and DII series and NSDL FPI series overlap in what they describe. Keep `EQ_FII_NET_NSE` and `EQ_FPI_NET_NSDL` as separate series. Do not sum them in dashboard roll-ups, charts or exports. The export is long-format and preserves each `series_code` independently.