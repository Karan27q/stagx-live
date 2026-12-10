"""End-to-end intelligence pipeline: scrape -> parse -> enrich -> diff -> validate -> store -> export."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from processor.build_database import build_all
from scraper.fetch_sources import fetch_all, load_config, load_latest_paths
from scraper.parse_leadership import parse_leadership_file
from scraper.parse_sources import (
    parse_offices_html,
    parse_sec_edgar,
    parse_wikidata,
    parse_wikipedia,
)

ROOT_DIR = Path(__file__).resolve().parent


def run(scrape: bool = False) -> dict:
    cfg = load_config(ROOT_DIR / "config" / "company.yaml")
    latest = load_latest_paths()

    if scrape or "leadership" not in latest:
        fetch_res = fetch_all(ROOT_DIR / "config" / "company.yaml")
        latest = load_latest_paths()
        manifest = fetch_res["manifest"]
    else:
        manifest_file = ROOT_DIR / "data" / "raw" / "fetch_manifest.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.exists() else []

    raw_executives = parse_leadership_file(
        latest["leadership"],
        source_url=cfg["sources"]["leadership"],
    )

    raw_locations = (
        parse_offices_html(latest["offices"].read_text(encoding="utf-8"), source_url=cfg["sources"]["offices"])
        if "offices" in latest and latest["offices"].exists()
        else []
    )

    wiki_summary = latest["wikipedia_summary"].read_text(encoding="utf-8") if "wikipedia_summary" in latest else ""
    wiki_wt = latest["wikipedia_wikitext"].read_text(encoding="utf-8") if "wikipedia_wikitext" in latest else ""
    wiki_data = parse_wikipedia(wiki_summary, wiki_wt, source_url=f"https://en.wikipedia.org/wiki/{cfg['company']['wikipedia_title']}")

    qid = wiki_data.get("wikibase_item") or cfg["company"].get("wikidata_id", "")
    wd_json = latest["wikidata"].read_text(encoding="utf-8") if "wikidata" in latest and latest["wikidata"].exists() else ""
    wikidata = parse_wikidata(wd_json, qid=qid)

    cik = str(cfg["company"]["sec_cik"]).zfill(10)
    sec_sub = latest["sec_submissions"].read_text(encoding="utf-8") if "sec_submissions" in latest else ""
    sec_facts = (
        latest["sec_companyfacts"].read_text(encoding="utf-8")
        if "sec_companyfacts" in latest and latest["sec_companyfacts"].exists()
        else None
    )
    sec_data = parse_sec_edgar(sec_sub, sec_facts, cik=cik)

    result = build_all(
        root_dir=ROOT_DIR,
        cfg=cfg,
        raw_executives=raw_executives,
        raw_locations=raw_locations,
        wiki_data=wiki_data,
        wikidata=wikidata,
        sec_data=sec_data,
        fetch_manifest=manifest,
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Datadog Company Intelligence Pipeline")
    parser.add_argument("--scrape", action="store_true", help="Fetch fresh raw data before processing")
    args = parser.parse_args()

    res = run(scrape=args.scrape)
    print(
        f"Pipeline complete: {len(res['executives'])} executives, "
        f"{len(res['locations'])} offices, {len(res['sec_filings'])} SEC filings, "
        f"{len(res['network']['nodes'])} network nodes."
    )


if __name__ == "__main__":
    main()
