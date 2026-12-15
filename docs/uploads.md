# Manual uploads

Sources with no permitted automated route (see `docs/sources.md`) are loaded from files the user
downloads in a browser and drops into the git-ignored `uploads/` folder. The runner
(`python -m fetchers.run`) picks them up after the automatic fetchers.

## How matching works

1. Every `.csv`, `.xls` or `.xlsx` directly inside `uploads/` is read into rows (`fetchers/tables.py`).
2. Each registered parser (`fetchers/uploads.py`, `PARSERS`) is asked `matches(filename, sheets)`. A
   parser must say yes only when it is certain, for example when the header row is exactly the one it
   was written for (`require_header`).
3. Exactly one parser must match. **No match, or more than one match, fails the file.**
4. The parser returns observations. Unknown columns or units raise `UnrecognisedLayoutError`
   (`require_header`, `require_unit`). A failed file stores nothing and is logged as `FAILED` in
   `fetch_log` with a generic message. Other files are still loaded.
5. Values are converted with `db.normalize` (`to_inr_crore`, `parse_number`, `to_iso_date`) and written
   with `db.database.upsert_observation`. Re-loading the same file changes nothing.

Rules for a new parser: write it only against a real sample file; never guess units; missing cells
become `None`, never 0; give each observation the registry unit and the right `provisional` or `final`
status (the latest NSDL day is provisional).

## Parsers

**None are written yet.** No real sample file existed in the workspace on 2026-12-14, and the layouts of
these sources were never confirmed (see "Fields not confirmed" in `docs/sources.md`), so the framework
is tested only with clearly labelled synthetic fixtures in `tests/`.

| Series | Source | Waiting for |
|---|---|---|
| EQ_FII_NET_NSE, EQ_DII_NET_NSE | NSE FII/FPI & DII trading activity | A real downloaded file (columns and units unconfirmed) |
| EQ_FPI_NET_NSDL, GSEC_FPI_FAR_NET_NSDL, FPI_DEBT_NET_NSDL | NSDL FPI Monitor "Export to Excel" | A real export. Negatives are written in brackets; the latest day is provisional |
| BANK_DEPOSITS_AGG, FOREX_RESERVES | RBI Weekly Statistical Supplement `.xlsx` | A real WSS file (units and cadence unconfirmed) |
| CORPBOND_OUTSTANDING_SEBI, REIT_INVIT_FUNDS_SEBI_M, AIF_COMMITMENTS_SEBI_Q | SEBI Bulletin | A table taken from the bulletin. The PDF is not parsed. SEBI quotes lakh crore (1 lakh crore = 100,000 crore) |
| RESIDEX_INDEX | NHB RESIDEX | A source that states index levels (the press release gives growth rates only) |
| REIT_PRICE_INDEX | Broker or exchange export | A decision on which REIT/InvIT to track, and a sample export |
| MF_SIP_INFLOW | AMFI | A located source file |

Not loadable at all (no permitted route): GSEC_10Y_YIELD (CCIL), COMMODITY_MCX_INDEX (MCX),
AIF_CAT_II_DEBT.
