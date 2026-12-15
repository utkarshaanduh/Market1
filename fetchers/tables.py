"""Read spreadsheet and CSV content into plain rows.

The legacy .xls format is read with python-calamine (MIT licence, actively maintained; decision
recorded in docs/dependencies.md). xlrd is deliberately not used.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from python_calamine import CalamineWorkbook

from fetchers.base import ParseError

Rows = list[list[Any]]


def workbook_rows(content: bytes) -> dict[str, Rows]:
    """All sheets of an .xls or .xlsx file as {sheet name: rows}."""
    try:
        workbook = CalamineWorkbook.from_filelike(io.BytesIO(content))
        return {name: workbook.get_sheet_by_name(name).to_python() for name in workbook.sheet_names}
    except Exception as exc:  # noqa: BLE001 - the reader raises several unrelated error types
        raise ParseError("file is not a readable spreadsheet") from exc


def csv_rows(content: bytes) -> Rows:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ParseError("CSV file is not UTF-8 text") from exc
    return [list(row) for row in csv.reader(io.StringIO(text))]


def file_rows(content: bytes, suffix: str) -> dict[str, Rows]:
    """Rows of an uploaded file by extension. A CSV is returned as a single sheet named 'csv'."""
    suffix = suffix.lower()
    if suffix == ".csv":
        return {"csv": csv_rows(content)}
    if suffix in (".xls", ".xlsx"):
        return workbook_rows(content)
    raise ParseError("unsupported file type")
