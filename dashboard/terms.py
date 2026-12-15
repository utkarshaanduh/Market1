"""Per-series attribution, terms and "what this is not" notes for display and export. Pure Python.

The wording comes from docs/sources.md (verified 2026-12-14). Nothing here fetches anything. Plain text
only: callers escape it before it is put into HTML (the dashboard does not use unsafe HTML at all).
"""

from __future__ import annotations

from dashboard.indicators import SeriesMeta

_BY_CODE: dict[str, str] = {
    "USDINR": (
        "Source: European Central Bank, euro foreign exchange reference rates (the ECB must be cited as "
        "source). USD/INR is derived as EUR/INR divided by EUR/USD. It is not the RBI or FBIL reference rate."
    ),
    "BTC_USD_PRICE": (
        "Source: Coin Metrics reference rate, obtained through the Frankfurter API. Coin Metrics data is "
        "licensed CC BY-NC 4.0 (attribution required, non-commercial use only). Price in USD only; this is a "
        "price, not a capital flow."
    ),
    "GOLD_SPOT_INR_OZ": (
        "International spot price (XAU priced in INR per troy ounce) from the Frankfurter API, a blend of "
        "central-bank fixings. It is NOT the Indian domestic gold price (IBJA). Frankfurter publishes no "
        "terms or service level, so this is best effort."
    ),
    "SILVER_SPOT_INR_OZ": (
        "International spot price (XAG priced in INR per troy ounce) from the Frankfurter API, a blend of "
        "central-bank fixings. It is NOT the Indian domestic silver price (IBJA). Frankfurter publishes no "
        "terms or service level, so this is best effort."
    ),
}

_AMFI = (
    "AMFI Monthly Report. AMFI terms: personal and non-commercial use only, and a significant portion of "
    "the site may not be stored. Ask AMFI for written permission before sharing or commercial use."
)
_BY_SOURCE_PREFIX: tuple[tuple[str, str], ...] = (
    ("AMFI", _AMFI),
    ("NSE", "NSE Terms of Use prohibit automated data collection. Data may only be loaded by manual upload "
            "of the official file, for personal non-commercial use with acknowledgement."),
    ("NSDL", "NSDL states that reproduction, redistribution and transmission of its data are strictly "
             "prohibited. Written permission is needed to automate or redistribute."),
    ("RBI", "RBI material may be reproduced accurately with acknowledgement of the RBI as the source. "
            "Automated access is blocked, so manual upload only."),
    ("CCIL", "CCIL terms prohibit automated collection and copying of non-downloadable content. No route."),
    ("SEBI", "SEBI terms page was not located, so no claim is made about permitted use."),
    ("MCX", "MCX blocks access (HTTP 403) and its terms could not be read. No route."),
    ("NHB", "NHB RESIDEX disclaimer was not read; no claim is made about permitted use."),
)


def terms_for(meta: SeriesMeta) -> str:
    """Attribution and terms text for a series. Always returns something."""
    if meta.code in _BY_CODE:
        return _BY_CODE[meta.code]
    for prefix, text in _BY_SOURCE_PREFIX:
        if meta.source.startswith(prefix):
            return text
    return "No terms recorded for this source. See docs/sources.md."


def scope_note(meta: SeriesMeta) -> str | None:
    """A short caution shown next to the series where the label could mislead; None if not needed."""
    if meta.code in ("GOLD_SPOT_INR_OZ", "SILVER_SPOT_INR_OZ"):
        return "International spot price, not the Indian domestic price."
    if meta.code == "USDINR":
        return "ECB-derived cross rate, not the RBI reference rate. Source: European Central Bank."
    if meta.code == "BTC_USD_PRICE":
        return "Price in USD, not a flow. Coin Metrics, CC BY-NC 4.0 (non-commercial)."
    if meta.code == "MF_AUM_TOTAL":
        return "AUM includes market movement; a rise is not necessarily inflow."
    if meta.metric_type == "PRICE":
        return "A price move, not a capital inflow."
    if meta.metric_type == "LEVEL":
        return "A balance. A rise is not necessarily a flow."
    if meta.metric_type == "PROXY":
        return "An indirect indicator, not a measured flow."
    return None
