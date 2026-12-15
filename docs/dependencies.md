# Dependency decisions

## python-calamine (reads the legacy AMFI `.xls`)

**Decision (2026-12-14): adopt `python-calamine==0.10.0`. Do not use `xlrd`.**

| Check | Finding |
|---|---|
| Licence | MIT (PyPI `License-Expression: MIT`). On the preferred list (Apache 2.0, MIT, BSD). |
| Maintenance | Releases on 2026-07-13, 2026-10-09, 2026-10-16, 2026-11-03 and 2026-11-27 (0.10.0). Well inside the 6-month window. Source: https://github.com/dimastbk/python-calamine. |
| Vulnerabilities | PyPI lists none for the project or for 0.10.0 (checked 2026-12-14). A Mend scan is still to be set up in sub-task 8. |
| Dependencies | None (`Requires:` is empty). Pre-built wheels for Windows, macOS and Linux (CPython 3.11 to 3.15), so no compiler is needed. |
| Function | Read the real `amnov2026repo.xls` (111,616 bytes) correctly: sheets `MCR_MonthlyReport` and `NSR`, Grand Total net inflow -4178.7159 crore, net AUM 8888835.3165 crore, Gold ETF net inflow 9076.7702 crore. |
| Alternative rejected | `xlrd` 2.0.2: last released 2025-06-14, outside the 6-month rule. |

Only `python_calamine.CalamineWorkbook.from_filelike` is used, in `fetchers/tables.py`. Content is read
from memory; nothing is written to disk and no macros or external links are executed.

## Other dependencies added in sub-task 3

None. HTTP uses `requests` (already pinned), CSV and zip handling use the standard library.

## Sub-tasks 5 to 7 (change indicators, dashboard, Excel export): no new pinned dependency

Checked 2026-12-14. Nothing was added to `requirements.txt`.

| Need | Used | Status |
|---|---|---|
| Excel writing | `XlsxWriter==3.3.6` through `pandas.ExcelWriter(engine="xlsxwriter")` | Already pinned in sub-task 1 (maintained, no known vulnerabilities). `openpyxl` is **not** used. |
| Reading the workbook back in tests | `python-calamine==0.10.0` through `pd.read_excel(engine="calamine")` | Already pinned in sub-task 3 (MIT, released 2026-11-27). Avoids openpyxl. |
| Dashboard and charts | `streamlit==1.68.0` (`st.line_chart`, `st.bar_chart`, `st.dataframe`, `st.download_button`) | Already pinned. |
| Coloured table cells | `pandas` Styler | Needs `jinja2`, which is **not** a direct pin: it is installed as a dependency of Streamlit (via altair and pydeck). |

**Open note on `jinja2` (transitive, not added by this work):** the installed version is 3.1.6, which is the
newest release on PyPI, and PyPI lists no known vulnerabilities for it. Its last release was 2025-03-05,
which is outside the 6-month maintenance window in the security rules. It cannot be replaced without
dropping Streamlit, so it is recorded here as a known exception to review, not hidden. A Mend scan is
still to be set up in sub-task 8.

