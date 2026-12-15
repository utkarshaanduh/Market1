"""Shared normalisation of units (to INR crore) and dates (to ISO 8601).

Rules:
  * Missing values (None, NaN, '', '-', 'NA', ...) become None, never 0.
  * Unknown units or unparseable values raise ValueError instead of being guessed.
  * Dates are parsed with an explicit allow-list of formats. Day-first is assumed for numeric
    dd-mm-yyyy / dd/mm/yyyy (Indian sources); there is no month-first fallback.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone

# --- Units -----------------------------------------------------------------------------------

# 1 INR crore = 10,000,000 INR = 100 lakh = 10 million = 0.01 billion.
_TO_INR_CRORE: dict[str, float] = {
    "INR_CRORE": 1.0,
    "INR_LAKH": 1.0 / 100.0,
    "INR_MILLION": 1.0 / 10.0,
    "INR_BILLION": 100.0,
    "INR": 1.0 / 10_000_000.0,
}

# Units that are valid in the registry but are not monetary amounts convertible to INR crore.
_NON_CONVERTIBLE_UNITS = frozenset(
    {"PERCENT", "INDEX_POINTS", "USD", "USD_MILLION", "USD_BILLION", "COUNT"}
)

KNOWN_UNITS = frozenset(_TO_INR_CRORE) | _NON_CONVERTIBLE_UNITS

_MISSING_TOKENS = frozenset({"", "-", "--", "—", "–", "na", "n/a", "nan", "null", "none", "nil"})


def parse_number(raw: object) -> float | None:
    """Parse a numeric value from a number or a string such as '1,23,456.78' or '(250.5)'.

    Returns None for missing values. Raises ValueError for non-numeric text.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("boolean is not a numeric value")
    if isinstance(raw, (int, float)):
        value = float(raw)
        return None if math.isnan(value) else _require_finite(value)
    if isinstance(raw, str):
        text = raw.strip()
        if text.lower() in _MISSING_TOKENS:
            return None
        negative = text.startswith("(") and text.endswith(")")
        if negative:
            text = text[1:-1]
        text = text.replace(",", "").replace("₹", "").replace("Rs.", "").strip()
        if not re.fullmatch(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", text):
            raise ValueError("value is not numeric")
        value = _require_finite(float(text))
        return -value if negative else value
    raise ValueError("unsupported value type")


def _require_finite(value: float) -> float:
    if math.isinf(value):
        raise ValueError("value is not finite")
    return value


def to_inr_crore(raw: object, unit: str) -> float | None:
    """Convert an amount in ``unit`` to INR crore. Missing input returns None, not 0."""
    factor = _TO_INR_CRORE.get(unit)
    if factor is None:
        if unit in _NON_CONVERTIBLE_UNITS:
            raise ValueError(f"unit {unit!r} cannot be converted to INR crore")
        raise ValueError(f"unknown unit {unit!r}")
    value = parse_number(raw)
    return None if value is None else value * factor


# --- Dates -----------------------------------------------------------------------------------

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
)


def to_iso_date(raw: object) -> str:
    """Return an ISO 8601 date string (YYYY-MM-DD) or raise ValueError."""
    if isinstance(raw, datetime):
        return raw.date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    if isinstance(raw, str):
        text = raw.strip()
        # Accept an ISO timestamp by taking its date part.
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ].*", text):
            text = text[:10]
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
    raise ValueError("unrecognised date")


def today_iso() -> str:
    """Today's date (UTC) as ISO 8601, for download_date."""
    return datetime.now(timezone.utc).date().isoformat()
