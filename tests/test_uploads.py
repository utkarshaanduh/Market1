"""Manual-upload framework tests. SYNTHETIC: the parser and the files below are invented to exercise the
framework. They do not describe any real NSE, NSDL, RBI or SEBI file layout."""

from fetchers.base import Observation, UnrecognisedLayoutError
from fetchers.uploads import (
    UploadParser, find_upload_files, load_uploads, require_header, require_unit,
)
from db.normalize import parse_number, to_inr_crore, to_iso_date
import pytest

from conftest import TODAY

SYNTHETIC_HEADER = ["Date", "Net (Rs. Crore)"]


class SyntheticParser(UploadParser):
    """Parses the invented 'synthetic_flow_*.csv' layout into EQ_FII_NET_NSE (series chosen only for the test)."""

    name = "synthetic"
    series_codes = ("EQ_FII_NET_NSE",)

    def matches(self, filename, sheets):
        rows = sheets.get("csv")
        return bool(rows) and [c.strip() for c in rows[0]] == SYNTHETIC_HEADER

    def parse(self, filename, sheets):
        rows = sheets["csv"]
        require_header(rows[0], SYNTHETIC_HEADER)
        require_unit("Rs. Crore", "rs. crore")
        return [
            Observation("EQ_FII_NET_NSE", to_iso_date(r[0]), to_inr_crore(r[1], "INR_CRORE"), "final", "INR_CRORE")
            for r in rows[1:] if r
        ]


class AlsoMatches(SyntheticParser):
    name = "also"


def _write(folder, name, text):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _load(conn, index, parsers, folder):
    return load_uploads(conn, index, parsers, folder, "2026-12-14", TODAY.isoformat())


def test_good_file_loads_with_brackets_negative_and_missing(conn, index, tmp_path):
    _write(tmp_path, "synthetic_flow_1.csv", "Date,Net (Rs. Crore)\n11-12-2026,\"(1,250.50)\"\n12-12-2026,-\n")
    [result] = _load(conn, index, [SyntheticParser()], tmp_path)
    assert result.status == "SUCCESS" and result.rows_inserted == 2
    rows = conn.execute("SELECT obs_date, value FROM observation ORDER BY obs_date").fetchall()
    assert [(r["obs_date"], r["value"]) for r in rows] == [("2026-12-11", -1250.5), ("2026-12-12", None)]


def test_reload_is_idempotent(conn, index, tmp_path):
    _write(tmp_path, "synthetic_flow_1.csv", "Date,Net (Rs. Crore)\n11-12-2026,100\n")
    _load(conn, index, [SyntheticParser()], tmp_path)
    [again] = _load(conn, index, [SyntheticParser()], tmp_path)
    assert again.rows_inserted == 0 and again.rows_updated == 0
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 1


def test_unrecognised_file_fails_loudly_and_stores_nothing(conn, index, tmp_path):
    _write(tmp_path, "mystery.csv", "Day,Amount\n11-12-2026,5\n")
    [result] = _load(conn, index, [SyntheticParser()], tmp_path)
    assert result.status == "FAILED" and "no parser" in result.error_message
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM fetch_log").fetchone()["status"] == "FAILED"


def test_no_parsers_registered_fails_every_file(conn, index, tmp_path):
    _write(tmp_path, "any.csv", "a,b\n1,2\n")
    [result] = _load(conn, index, [], tmp_path)
    assert result.status == "FAILED"


def test_ambiguous_match_fails(conn, index, tmp_path):
    _write(tmp_path, "synthetic_flow_1.csv", "Date,Net (Rs. Crore)\n11-12-2026,100\n")
    [result] = _load(conn, index, [SyntheticParser(), AlsoMatches()], tmp_path)
    assert result.status == "FAILED" and "more than one" in result.error_message


def test_bad_file_does_not_stop_good_file(conn, index, tmp_path):
    _write(tmp_path, "a_bad.csv", "x,y\n1,2\n")
    _write(tmp_path, "b_good.csv", "Date,Net (Rs. Crore)\n11-12-2026,100\n")
    results = _load(conn, index, [SyntheticParser()], tmp_path)
    assert [r.status for r in results] == ["FAILED", "SUCCESS"]


def test_bad_value_in_file_stores_nothing_from_that_file(conn, index, tmp_path):
    _write(tmp_path, "synthetic_flow_1.csv", "Date,Net (Rs. Crore)\n11-12-2026,100\n12-12-2026,abc\n")
    [result] = _load(conn, index, [SyntheticParser()], tmp_path)
    assert result.status == "FAILED"
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 0


def test_require_header_and_unit():
    require_header([" Date ", "NET (Rs. Crore)"], SYNTHETIC_HEADER)
    with pytest.raises(UnrecognisedLayoutError):
        require_header(["Date", "Net (Rs. Crore)", "Extra"], SYNTHETIC_HEADER)
    require_unit("Rs. Crore", "Rs. Crore")
    with pytest.raises(UnrecognisedLayoutError):
        require_unit("Rs. Lakh", "Rs. Crore")


def test_only_supported_plain_files_are_found(tmp_path):
    _write(tmp_path, "a.csv", "x")
    _write(tmp_path, "b.txt", "x")
    (tmp_path / "sub").mkdir()
    assert [p.name for p in find_upload_files(tmp_path)] == ["a.csv"]
    assert find_upload_files(tmp_path / "missing") == []


def test_real_parser_registry_is_empty_until_real_samples_exist():
    from fetchers.uploads import PARSERS
    assert PARSERS == ()
