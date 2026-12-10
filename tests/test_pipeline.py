"""Validation tests for the Datadog Company Intelligence pipeline."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

from processor.ai_enrich import extract_education, grounded
from processor.diff_leadership import compute_leadership_diff

ROOT = Path(__file__).resolve().parent.parent


def test_exports_exist():
    assert (ROOT / "database" / "company_intel.db").exists()
    assert (ROOT / "data" / "executives.csv").exists()
    assert (ROOT / "data" / "executives.json").exists()
    assert (ROOT / "web" / "data" / "executives.json").exists()
    assert (ROOT / "web" / "data" / "company.json").exists()
    assert (ROOT / "web" / "data" / "fetch_manifest.json").exists()


def test_every_executive_has_non_empty_name_and_title():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    assert len(execs) > 0
    for e in execs:
        assert isinstance(e["name"], str) and e["name"].strip()
        assert isinstance(e["title"], str) and e["title"].strip()


def test_exactly_one_ceo():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    ceos = [e for e in execs if e["is_ceo"] is True]
    assert len(ceos) == 1
    assert ceos[0]["name"] == "Olivier Pomel"


def test_no_duplicate_normalized_names():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    names = [e["normalized_name"] for e in execs]
    assert len(names) == len(set(names))


def test_linkedin_urls_are_valid_or_null():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    for e in execs:
        url = e["linkedin_url"]
        assert url is None or url.startswith("https://www.linkedin.com/")


def test_prior_companies_are_grounded_in_bio():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    for e in execs:
        bio_lower = (e.get("bio") or "").lower()
        for company in e.get("prior_companies", []):
            assert company.lower() in bio_lower, f"{company!r} not grounded in bio for {e['name']}"


def test_mba_is_parsed_as_mba_not_ba():
    sample_bio = "Jane Doe holds an M.B.A. from Harvard Business School and a B.S. in Engineering."
    edu = extract_education(sample_bio)
    joined = " | ".join(edu)
    assert "MBA" in joined
    # Ensure BA was not falsely extracted from M.B.A.
    assert not any(item == "BA" or item.startswith("BA ") for item in edu)


def test_grounding_rejects_invented_entities():
    ok, rejected = grounded(["Wireless Generation", "FakeCorp Inc."], "VP Technology at Wireless Generation.")
    assert ok == ["Wireless Generation"]
    assert rejected == ["FakeCorp Inc."]


def test_exports_csv_json_and_sqlite_agree():
    json_execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    web_execs = json.loads((ROOT / "web" / "data" / "executives.json").read_text(encoding="utf-8"))

    with (ROOT / "data" / "executives.csv").open("r", encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))

    conn = sqlite3.connect(ROOT / "database" / "company_intel.db")
    db_count = conn.execute("SELECT COUNT(*) FROM executives").fetchone()[0]
    loc_db_count = conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0]
    sec_db_count = conn.execute("SELECT COUNT(*) FROM sec_filings").fetchone()[0]
    conn.close()

    web_locs = json.loads((ROOT / "web" / "data" / "locations.json").read_text(encoding="utf-8"))
    web_sec = json.loads((ROOT / "web" / "data" / "sec_filings.json").read_text(encoding="utf-8"))

    assert len(json_execs) == len(web_execs) == len(csv_rows) == db_count
    assert len(web_locs) == loc_db_count
    assert len(web_sec) == sec_db_count


def test_leadership_diff_detection():
    prev = [
        {"normalized_name": "olivier pomel", "name": "Olivier Pomel", "title": "CEO & CO-FOUNDER"},
        {"normalized_name": "jane doe", "name": "Jane Doe", "title": "VP"},
    ]
    curr = [
        {"normalized_name": "olivier pomel", "name": "Olivier Pomel", "title": "CEO & Chair"},
        {"normalized_name": "john smith", "name": "John Smith", "title": "CFO"},
    ]
    diff = compute_leadership_diff(curr, prev)
    assert diff["has_changes"] is True
    assert diff["added"] == [{"name": "John Smith", "title": "CFO"}]
    assert diff["removed"] == [{"name": "Jane Doe", "title": "VP"}]
    assert diff["title_changed"] == [
        {"name": "Olivier Pomel", "old_title": "CEO & CO-FOUNDER", "new_title": "CEO & Chair"}
    ]


def test_department_and_prior_company_accuracy():
    execs = json.loads((ROOT / "data" / "executives.json").read_text(encoding="utf-8"))
    by_name = {e["name"]: e for e in execs}

    assert by_name["David Galloreese"]["department"] == "People & Culture"
    assert by_name["Yanbing Li"]["department"] == "Product"

    assert "AWS" not in by_name["Alexis Lê-Quôc"]["prior_companies"]
    assert "VLC media player" not in by_name["Olivier Pomel"]["prior_companies"]
    assert "News Corp" not in by_name["Olivier Pomel"]["prior_companies"]
    assert "Harvard Business School" not in by_name["David Obstler"]["prior_companies"]

    for inv_co in ("CrowdStrike", "Snowflake", "Coupa"):
        assert inv_co not in by_name["Matt Jacobson"]["prior_companies"]
        assert inv_co in by_name["Matt Jacobson"]["investments"]

    assert "Dropbox" not in by_name["Shardul Shah"]["prior_companies"]
    assert "Dropbox" in by_name["Shardul Shah"]["investments"]

    for e in execs:
        bio_lower = (e.get("bio") or "").lower()
        for inv in e.get("investments", []):
            assert inv.lower() in bio_lower

