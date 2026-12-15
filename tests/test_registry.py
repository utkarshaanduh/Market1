import pytest

from db.database import init_db
from db.registry import (
    EXPECTED_DOMAIN_COUNT, load_registry, series_access, sync_registry, validate_registry,
)

EXPECTED_DOMAIN_CODES = {
    "LISTED_EQUITIES", "GOVERNMENT_BONDS", "CORPORATE_DEBT", "MUTUAL_FUNDS", "CASH_BANK_DEPOSITS",
    "GOLD_SILVER", "COMMODITIES", "CURRENCY_FX", "REITS_INVITS", "REAL_ESTATE",
    "FARMLAND_TIMBERLAND", "PE_VC", "PRIVATE_CREDIT", "CRYPTO", "ART_COLLECTIBLES",
}


def test_registry_loads_and_covers_all_15_domains():
    reg = load_registry()
    domains = reg["domains"]
    assert len(domains) == EXPECTED_DOMAIN_COUNT == 15
    assert {d["code"] for d in domains} == EXPECTED_DOMAIN_CODES
    assert sorted(d["display_order"] for d in domains) == list(range(1, 16))


def test_domains_without_sources_are_low_coverage():
    for d in load_registry()["domains"]:
        if not d["series"]:
            assert d["coverage"] == "Low"


def test_verified_flag_is_bool_and_verified_series_are_automated():
    for d in load_registry()["domains"]:
        for s in d["series"]:
            assert isinstance(s["verified"], bool)
            if s["verified"]:
                assert s["access"] == "AUTOMATED"


def test_every_series_has_access_and_url():
    for d in load_registry()["domains"]:
        for s in d["series"]:
            assert s["access"] in {"AUTOMATED", "MANUAL_UPLOAD", "NONE"}
            assert s["url"]


def test_series_access_is_read_from_yaml_and_fetchers_match_it():
    from fetchers.run import AUTOMATIC_FETCHERS

    access = series_access(load_registry())
    assert len(access) == 23
    for fetcher in AUTOMATIC_FETCHERS:
        assert all(access[code] == "AUTOMATED" for code in fetcher.series_codes)
    automated = {code for code, route in access.items() if route == "AUTOMATED"}
    assert automated == {code for f in AUTOMATIC_FETCHERS for code in f.series_codes}


def test_series_access_rejects_missing_value():
    reg = load_registry()
    del reg["domains"][0]["series"][0]["access"]
    with pytest.raises(ValueError):
        series_access(reg)


def test_registry_syncs_into_db_idempotently():
    reg = load_registry()
    conn = init_db(":memory:")
    sync_registry(conn, reg)
    sync_registry(conn, reg)
    assert conn.execute("SELECT COUNT(*) FROM domain").fetchone()[0] == 15
    expected = sum(len(d["series"]) for d in reg["domains"])
    assert conn.execute("SELECT COUNT(*) FROM series").fetchone()[0] == expected
    conn.close()


def test_validation_rejects_bad_entries():
    reg = load_registry()
    reg["domains"][0]["series"][0]["metric_type"] = "BOGUS"
    with pytest.raises(ValueError):
        validate_registry(reg)
