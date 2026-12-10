"""Fetch public sources defined in config/company.yaml and record a manifest."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import requests
import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config" / "company.yaml"
RAW_DIR = ROOT_DIR / "data" / "raw"


def load_config(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def fetch_url(
    session: requests.Session,
    name: str,
    url: str,
    headers: dict[str, str],
    timeout: int,
    delay: float,
    as_json: bool = False,
) -> tuple[str, dict[str, Any]]:
    t0 = time.time()
    status: int | str
    body = ""
    try:
        resp = session.get(url, headers=headers, timeout=timeout)
        body = resp.text
        status = resp.status_code
    except requests.RequestException as exc:
        status = f"error: {exc}"

    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if as_json:
        ext = "json"
    elif name == "robots":
        ext = "txt"
    else:
        ext = "html"

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / f"{name}_{ts}.{ext}"
    out_path.write_text(body, encoding="utf-8")

    entry = {
        "source": name,
        "url": url,
        "status": status,
        "bytes": len(body.encode("utf-8")),
        "latency_s": round(time.time() - t0, 2),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "saved_as": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    if delay > 0:
        time.sleep(delay)
    return body, entry


def fetch_all(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    cfg = load_config(config_path)
    company = cfg["company"]
    sources = cfg["sources"]
    http_cfg = cfg["http"]

    headers = {"User-Agent": http_cfg["user_agent"]}
    timeout = int(http_cfg.get("timeout_seconds", 20))
    delay = float(http_cfg.get("delay_seconds", 0.8))

    manifest: list[dict[str, Any]] = []
    latest_paths: dict[str, str] = {}

    session = requests.Session()

    # 1. Static / direct URLs
    direct_targets: list[tuple[str, str, bool]] = [
        ("robots", sources["robots"], False),
        ("leadership", sources["leadership"], False),
        ("offices", sources["offices"], False),
        ("newsroom", sources["newsroom"], False),
        ("wikipedia_summary", sources["wikipedia_summary"], True),
        ("wikipedia_wikitext", sources["wikipedia_wikitext"], True),
    ]

    wiki_summary_body = ""
    for name, url, as_json in direct_targets:
        body, entry = fetch_url(session, name, url, headers, timeout, delay, as_json=as_json)
        manifest.append(entry)
        latest_paths[name] = entry["saved_as"]
        if name == "wikipedia_summary":
            wiki_summary_body = body

    # 2. Discover Wikidata QID dynamically from Wikipedia summary when available
    qid = company.get("wikidata_id", "")
    try:
        summary_data = json.loads(wiki_summary_body) if wiki_summary_body else {}
        if summary_data.get("wikibase_item"):
            qid = summary_data["wikibase_item"]
    except json.JSONDecodeError:
        pass

    if qid and "{qid}" in sources.get("wikidata_entity", ""):
        wd_url = sources["wikidata_entity"].format(qid=qid)
        _, entry = fetch_url(session, "wikidata", wd_url, headers, timeout, delay, as_json=True)
        manifest.append(entry)
        latest_paths["wikidata"] = entry["saved_as"]

    # 3. SEC EDGAR submissions + companyfacts
    cik = str(company["sec_cik"]).zfill(10)
    sec_sub_url = sources["sec_submissions"].format(cik=cik)
    _, entry = fetch_url(session, "sec_submissions", sec_sub_url, headers, timeout, delay, as_json=True)
    manifest.append(entry)
    latest_paths["sec_submissions"] = entry["saved_as"]

    if "sec_companyfacts" in sources:
        sec_facts_url = sources["sec_companyfacts"].format(cik=cik)
        _, entry = fetch_url(session, "sec_companyfacts", sec_facts_url, headers, timeout, delay, as_json=True)
        manifest.append(entry)
        latest_paths["sec_companyfacts"] = entry["saved_as"]

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / "fetch_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (RAW_DIR / "latest_paths.json").write_text(json.dumps(latest_paths, indent=2), encoding="utf-8")
    return {"manifest": manifest, "latest_paths": latest_paths}


def load_latest_paths() -> dict[str, Path]:
    latest_file = RAW_DIR / "latest_paths.json"
    if latest_file.exists():
        data = json.loads(latest_file.read_text(encoding="utf-8"))
        return {k: ROOT_DIR / v for k, v in data.items()}

    # Fallback: pick newest file per prefix in data/raw
    mapping: dict[str, Path] = {}
    if not RAW_DIR.exists():
        return mapping
    for p in sorted(RAW_DIR.iterdir()):
        if p.name in ("fetch_manifest.json", "latest_paths.json") or not p.is_file():
            continue
        prefix = p.stem.rsplit("_", 1)[0]
        mapping[prefix] = p
    return mapping


if __name__ == "__main__":
    result = fetch_all()
    print(f"Fetched {len(result['manifest'])} sources -> data/raw/fetch_manifest.json")
