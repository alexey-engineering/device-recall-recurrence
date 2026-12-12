import gzip
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from device_recall_recurrence import analysis, fetch, ingest

ROOT = Path(__file__).resolve().parents[1]


def archive(path: Path, records: list[dict]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("data.json", json.dumps({"meta": {}, "results": records}, indent=2))


@pytest.fixture
def raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()

    def recall(number, event, start, end, cause="Software design", fei="1", code="AAA"):
        return {"product_res_number": number, "res_event_number": event, "firm_fei_number": fei,
                "product_code": code, "event_date_initiated": start, "event_date_terminated": end,
                "root_cause_description": cause, "additional_info_contact": "Jane Roe 555-0100",
                "recalling_firm": "Acme", "address_1": "1 Main St"}

    archive(raw / fetch.archive_name("recall"), [
        recall("Z-1", "100", "2010-01-01", "2010-06-01"),
        recall("Z-2", "100", "2010-01-01", "2010-07-01"),                  # same event, closes later
        recall("Z-3", "101", "2010-06-15", "2010-12-01", "Device Design"),  # starts while 100 is open
        recall("Z-4", "102", "2011-07-01", None),                          # still open
        recall("Z-5", "103", "2010-08-01", None, fei="2"),                 # other manufacturer
        recall("Z-6", "104", "2010-08-01", None, code="BBB"),              # other device type
        recall("Z-7", "105", "2010-08-01", None, code="???"),              # code not in the FDA catalogue
    ])
    archive(raw / fetch.archive_name("enforcement"), [{"recall_number": "Z-1", "classification": "Class II"}])
    archive(raw / fetch.archive_name("classification"), [
        {"product_code": c, "device_name": "Pump, infusion", "medical_specialty_description": "General Hospital"}
        for c in ("AAA", "BBB")])
    return raw


@pytest.fixture
def links(raw_dir: Path, tmp_path: Path) -> dict:
    ingest.write_snapshot(raw_dir, tmp_path / "snapshot")
    ingest.load_snapshot(tmp_path / "snapshot", tmp_path / "db/recalls.db")
    con = sqlite3.connect(tmp_path / "db/recalls.db")
    con.row_factory = sqlite3.Row
    con.executescript((ROOT / "sql/01_recall_chains.sql").read_text(encoding="utf-8"))
    return {r["event_id"]: dict(r) for r in con.execute("SELECT * FROM recurrence")}


def test_products_of_one_event_collapse_and_close_with_the_last_one(links):
    assert links["100"]["products"] == 2
    assert links["100"]["closed"] == "2010-07-01"


def test_recurrence_counts_only_recalls_started_after_closure(links):
    assert links["100"]["next_after_start"] == "2010-06-15"
    assert links["100"]["next_after_close"] == "2011-07-01"


def test_chains_do_not_cross_manufacturers_or_device_types(links):
    assert links["103"]["next_after_start"] is None
    assert links["104"]["next_after_start"] is None
    assert "105" not in links


def test_same_cause_recurrence_requires_the_same_category(links):
    assert links["100"]["next_same_cause"] == "2011-07-01"
    assert links["101"]["next_same_cause"] is None


def test_snapshot_never_contains_firm_or_contact_details(raw_dir, tmp_path):
    ingest.write_snapshot(raw_dir, tmp_path / "snapshot")
    stored = b"".join(gzip.decompress(p.read_bytes()) for p in (tmp_path / "snapshot").glob("*.gz"))
    for secret in (b"Jane Roe", b"555-0100", b"Acme", b"Main St"):
        assert secret not in stored


def test_tampered_snapshot_is_rejected(raw_dir, tmp_path):
    snapshot = tmp_path / "snapshot"
    ingest.write_snapshot(raw_dir, snapshot)
    (snapshot / "recall.csv.gz").write_bytes(gzip.compress(b"tampered"))
    with pytest.raises(ValueError, match="sha256"):
        ingest.load_snapshot(snapshot, tmp_path / "recalls.db")


def test_archive_with_extra_members_is_rejected(tmp_path):
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("data.json", "{}")
        z.writestr("../evil.py", "")
    with pytest.raises(ValueError, match="one JSON member"):
        list(ingest.iter_results(tmp_path / "bad.zip"))


def test_streaming_parser_handles_records_split_across_chunks(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "CHUNK", 7)
    records = [{"name": "Diseño ]},{ \"x\"", "n": i} for i in range(20)]
    archive(tmp_path / "a.zip", records)
    with zipfile.ZipFile(tmp_path / "utf8.zip", "w") as z:
        z.writestr("data.json", json.dumps({"results": records}, indent=2, ensure_ascii=False))
    assert list(ingest.iter_results(tmp_path / "a.zip")) == records
    assert list(ingest.iter_results(tmp_path / "utf8.zip")) == records


@pytest.mark.parametrize("url", [
    "http://download.open.fda.gov/x", "https://example.com/x",
    "https://download.open.fda.gov.example.com/x", "https://user@download.open.fda.gov/x", "file:///etc/passwd"])
def test_downloads_are_limited_to_the_official_host(url):
    with pytest.raises(ValueError, match="refusing"):
        fetch.check_url(url)


def test_redirects_are_refused():
    with pytest.raises(ValueError, match="redirect"):
        fetch.NoRedirect().redirect_request(None, io.BytesIO(), 302, "", {}, "https://example.com")


def test_observations_are_censored_at_the_cutoff():
    row = {"fei": "1", "closed": "2020-01-01", "next_after_close": None}
    assert analysis.observations([row], "2020-01-31") == [("1", 30, False)]


def test_committed_report_matches_the_published_snapshot(tmp_path):
    """End-to-end: the committed results must be exactly what the snapshot produces.

    The Cox estimates were also checked against R 4.5 survival::coxph (Efron ties, robust variance).
    """
    ingest.load_snapshot(ROOT / "data/snapshot", tmp_path / "recalls.db")
    fresh = analysis.rounded(analysis.run(tmp_path / "recalls.db", ROOT / "sql"))
    committed = json.loads((ROOT / "reports/results.json").read_text(encoding="utf-8"))
    model, committed_model = fresh.pop("model"), committed.pop("model")
    assert fresh == committed
    for term, expected in committed_model.items():
        assert model[term] == pytest.approx(expected, abs=2e-4)
    r_reference = {"hr": 1.2381, "low": 1.1154, "high": 1.3743}
    assert model["Software"] == pytest.approx(r_reference, abs=5e-4)
