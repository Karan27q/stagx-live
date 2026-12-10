"""Deduplicate records, audit data quality, build SQLite DB, and export CSV/JSON."""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from processor.ai_enrich import enrich_executive, generate_insights
from processor.diff_leadership import run_diff
from processor.schemas import (
    AIInsight,
    CompanyPayload,
    DataQualityIssue,
    Executive,
    KPIItem,
    NetworkEdge,
    NetworkEntity,
    OfficeLocation,
    SecFiling,
)


def dedupe_executives(raw_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for rec in raw_records:
        key = rec["normalized_name"]
        if key not in merged:
            merged[key] = dict(rec)
            continue

        cur = merged[key]
        cur["is_founder"] = bool(cur.get("is_founder") or rec.get("is_founder"))
        cur["is_c_suite"] = bool(cur.get("is_c_suite") or rec.get("is_c_suite"))
        cur["is_board_member"] = bool(cur.get("is_board_member") or rec.get("is_board_member"))
        cur["is_ceo"] = bool(cur.get("is_ceo") or rec.get("is_ceo"))

        # Prefer leadership section title over generic "Datadog" board placeholder
        if rec.get("section") == "leadership" and cur.get("section") != "leadership":
            cur["title"] = rec["title"]
            cur["section"] = "leadership"

        if not cur.get("linkedin_url") and rec.get("linkedin_url"):
            cur["linkedin_url"] = rec["linkedin_url"]
        if not cur.get("photo_url") and rec.get("photo_url"):
            cur["photo_url"] = rec["photo_url"]
        if len(rec.get("bio", "")) > len(cur.get("bio", "")):
            cur["bio"] = rec["bio"]

    ordered: list[dict[str, Any]] = []
    for rec in merged.values():
        if rec.get("is_founder"):
            rec["role_type"] = "Founder"
        elif rec.get("is_c_suite"):
            rec["role_type"] = "C-Suite"
        else:
            rec["role_type"] = "Board"
        ordered.append(rec)

    # Sort CEO first, then Founders, then C-Suite, then Board
    ordered.sort(
        key=lambda r: (
            0 if r.get("is_ceo") else 1,
            0 if r.get("is_founder") else 1,
            0 if r.get("is_c_suite") else 1,
            r["name"],
        )
    )
    return ordered


def build_network(
    company_name: str,
    executives: list[dict[str, Any]],
    wiki_data: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entities: list[dict[str, Any]] = [
        {
            "id": "company:datadog",
            "label": company_name,
            "node_type": "Company",
            "subtitle": "NASDAQ: DDOG",
            "date": "2010",
            "source_url": "https://www.datadoghq.com/",
        }
    ]
    edges: list[dict[str, Any]] = []
    seen_ids = {"company:datadog"}

    def add_node(nid: str, label: str, ntype: str, subtitle: str = "", date: str | None = None, source_url: str = "", relation: str = "") -> None:
        if nid not in seen_ids:
            seen_ids.add(nid)
            entities.append({
                "id": nid,
                "label": label,
                "node_type": ntype,
                "subtitle": subtitle,
                "date": date,
                "source_url": source_url,
            })
            if relation:
                edges.append({"source": "company:datadog", "target": nid, "relation": relation})

    # Founders
    for e in executives:
        if e.get("is_founder"):
            nid = f"founder:{e['normalized_name'].replace(' ', '_')}"
            add_node(nid, e["name"], "Founder", e["title"], "2010", e["source_url"], "Founded by")

    # Investors / VC firms grounded in Board bios
    investor_patterns = [
        ("Index Ventures", "Venture Investor (Board: Shardul Shah)"),
        ("ICONIQ", "Growth Investor (Board: Matt Jacobson)"),
    ]
    for inv_name, inv_sub in investor_patterns:
        for e in executives:
            if inv_name.lower() in (e.get("bio", "") + " " + e.get("title", "")).lower():
                nid = f"investor:{inv_name.lower().replace(' ', '_')}"
                add_node(nid, inv_name, "Investor", inv_sub, None, e["source_url"], "Backed by")
                break

    # Acquisitions from Wikipedia
    for acq in wiki_data.get("acquisitions", []):
        slug = re.sub(r"[^a-z0-9]+", "_", acq["name"].lower()).strip("_")
        add_node(
            f"acq:{slug}",
            acq["name"],
            "Acquisition",
            acq.get("description", ""),
            acq.get("date"),
            acq.get("source_url", ""),
            "Acquired",
        )

    # Cloud & Tech partners from Wikipedia
    for partner in wiki_data.get("partners", []):
        slug = re.sub(r"[^a-z0-9]+", "_", partner.lower()).strip("_")
        add_node(
            f"partner:{slug}",
            partner,
            "Partner",
            "Cloud / Platform Integration",
            None,
            wiki_data.get("source_url", ""),
            "Integrates with",
        )

    return entities, edges


def build_kpis(
    cfg: dict[str, Any],
    wiki_data: dict[str, Any],
    sec_data: dict[str, Any],
    executives: list[dict[str, Any]],
    locations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    infobox = wiki_data.get("infobox", {})
    sec_xbrl = sec_data.get("xbrl", {})
    sec_meta = sec_data.get("meta", {})
    now_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    rev_val = infobox.get("revenue", "$3.43 billion (2025)")
    rev_source = "Wikipedia Infobox / Form 10-K"
    rev_date = "FY 2025"
    if sec_xbrl.get("revenue"):
        dollars = sec_xbrl["revenue"]["val"]
        rev_val = f"${dollars / 1e9:.2f}B"
        rev_source = "SEC EDGAR XBRL (10-K)"
        rev_date = sec_xbrl["revenue"].get("end", "FY")

    ni_val = infobox.get("net_income", "$108 million (2025)")
    ni_source = "Wikipedia Infobox / Form 10-K"
    ni_date = "FY 2025"
    if sec_xbrl.get("net_income"):
        dollars = sec_xbrl["net_income"]["val"]
        ni_val = f"${dollars / 1e6:.1f}M"
        ni_source = "SEC EDGAR XBRL (10-K)"
        ni_date = sec_xbrl["net_income"].get("end", "FY")

    emp_val = infobox.get("num_employees", "8,100 (2025)")

    return [
        {
            "key": "revenue",
            "label": "Annual Revenue",
            "value": rev_val,
            "subtext": "FY Annualized",
            "source": rev_source,
            "as_of": rev_date,
        },
        {
            "key": "net_income",
            "label": "Net Income",
            "value": ni_val,
            "subtext": "GAAP Net Income",
            "source": ni_source,
            "as_of": ni_date,
        },
        {
            "key": "employees",
            "label": "Global Employees",
            "value": emp_val,
            "subtext": "Worldwide headcount",
            "source": "Wikipedia Infobox (10-K)",
            "as_of": "2025",
        },
        {
            "key": "ticker",
            "label": "Public Ticker",
            "value": f"{cfg['company']['exchange']}: {cfg['company']['ticker']}",
            "subtext": f"SIC {sec_meta.get('sic', '7372')}",
            "source": "SEC EDGAR Submissions",
            "as_of": now_date,
        },
        {
            "key": "cik",
            "label": "SEC CIK",
            "value": str(cfg["company"]["sec_cik"]).zfill(10),
            "subtext": f"Inc. {sec_meta.get('state_of_incorporation', 'NV')}",
            "source": "SEC EDGAR",
            "as_of": now_date,
        },
        {
            "key": "founded",
            "label": "Founded",
            "value": str(cfg["company"].get("founded_year", 2010)),
            "subtext": cfg["company"].get("hq_city", "New York City"),
            "source": "Wikipedia & Wikidata",
            "as_of": now_date,
        },
        {
            "key": "leadership_count",
            "label": "Leadership & Board",
            "value": str(len(executives)),
            "subtext": f"{sum(1 for e in executives if e['is_c_suite'])} Execs / {sum(1 for e in executives if e['is_board_member'])} Board",
            "source": "Official Leadership Page",
            "as_of": now_date,
        },
        {
            "key": "offices",
            "label": "Global Offices",
            "value": str(len(locations)),
            "subtext": "Worldwide locations",
            "source": "Official Contact Page",
            "as_of": now_date,
        },
    ]


def write_sqlite(
    db_path: Path,
    company: dict[str, Any],
    executives: list[dict[str, Any]],
    locations: list[dict[str, Any]],
    products_services: list[dict[str, Any]],
    network_entities: list[dict[str, Any]],
    network_edges: list[dict[str, Any]],
    sec_filings: list[dict[str, Any]],
    data_quality_issues: list[dict[str, Any]],
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE companies (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            ticker TEXT NOT NULL,
            exchange TEXT NOT NULL,
            sec_cik TEXT NOT NULL,
            sic TEXT,
            founded_year INTEGER,
            hq_city TEXT,
            website TEXT,
            wikidata_id TEXT,
            description TEXT,
            last_refreshed TEXT
        );

        CREATE TABLE executives (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            normalized_name TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            role_type TEXT NOT NULL,
            is_founder INTEGER NOT NULL,
            is_c_suite INTEGER NOT NULL,
            is_board_member INTEGER NOT NULL,
            is_ceo INTEGER NOT NULL,
            department TEXT NOT NULL,
            photo_url TEXT,
            bio TEXT,
            linkedin_url TEXT,
            summary TEXT,
            prior_companies TEXT,
            investments TEXT,
            education TEXT,
            career_timeline TEXT,
            tenure_start INTEGER,
            age INTEGER,
            compensation_usd REAL,
            enrichment_engine TEXT,
            source_url TEXT,
            last_verified TEXT
        );

        CREATE TABLE locations (
            id INTEGER PRIMARY KEY,
            city TEXT NOT NULL,
            country TEXT,
            region TEXT NOT NULL,
            address TEXT NOT NULL,
            maps_url TEXT,
            lat REAL,
            lon REAL,
            is_hq INTEGER NOT NULL,
            hq_label TEXT,
            source_url TEXT
        );

        CREATE TABLE products_services (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT,
            source_url TEXT
        );

        CREATE TABLE network_entities (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            node_type TEXT NOT NULL,
            subtitle TEXT,
            date TEXT,
            source_url TEXT
        );

        CREATE TABLE network_edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            target TEXT NOT NULL,
            relation TEXT NOT NULL
        );

        CREATE TABLE sec_filings (
            id INTEGER PRIMARY KEY,
            form TEXT NOT NULL,
            filing_date TEXT NOT NULL,
            report_date TEXT,
            accession_number TEXT NOT NULL,
            primary_document TEXT,
            description TEXT,
            url TEXT NOT NULL
        );

        CREATE TABLE data_quality_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT NOT NULL,
            entity_name TEXT NOT NULL,
            field TEXT NOT NULL,
            issue TEXT NOT NULL,
            severity TEXT NOT NULL,
            source_url TEXT
        );
        """
    )

    cur.execute(
        """
        INSERT INTO companies (id, name, ticker, exchange, sec_cik, sic, founded_year, hq_city, website, wikidata_id, description, last_refreshed)
        VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            company["name"],
            company["ticker"],
            company["exchange"],
            company["sec_cik"],
            company.get("sic", ""),
            company.get("founded_year", 2010),
            company.get("hq_city", ""),
            company["website"],
            company.get("wikidata_id"),
            company["description"],
            company["last_refreshed"],
        ),
    )

    for e in executives:
        cur.execute(
            """
            INSERT INTO executives (
                id, name, normalized_name, title, role_type, is_founder, is_c_suite,
                is_board_member, is_ceo, department, photo_url, bio, linkedin_url, summary,
                prior_companies, investments, education, career_timeline, tenure_start, age, compensation_usd,
                enrichment_engine, source_url, last_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                e["id"],
                e["name"],
                e["normalized_name"],
                e["title"],
                e["role_type"],
                int(e["is_founder"]),
                int(e["is_c_suite"]),
                int(e["is_board_member"]),
                int(e["is_ceo"]),
                e["department"],
                e.get("photo_url"),
                e.get("bio", ""),
                e.get("linkedin_url"),
                e.get("summary", ""),
                json.dumps(e.get("prior_companies", [])),
                json.dumps(e.get("investments", [])),
                json.dumps(e.get("education", [])),
                json.dumps(e.get("career_timeline", [])),
                e.get("tenure_start"),
                e.get("age"),
                e.get("compensation_usd"),
                e.get("enrichment_engine", "rules"),
                e["source_url"],
                e["last_verified"],
            ),
        )

    for loc in locations:
        cur.execute(
            """
            INSERT INTO locations (id, city, country, region, address, maps_url, lat, lon, is_hq, hq_label, source_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                loc["id"],
                loc["city"],
                loc.get("country", ""),
                loc["region"],
                loc["address"],
                loc["maps_url"],
                loc["lat"],
                loc["lon"],
                int(loc["is_hq"]),
                loc.get("hq_label"),
                loc["source_url"],
            ),
        )

    for idx, prod in enumerate(products_services, start=1):
        cur.execute(
            "INSERT INTO products_services (id, name, category, source_url) VALUES (?, ?, ?, ?)",
            (idx, prod["name"], prod.get("category", "Platform"), prod.get("source_url", "")),
        )

    for ne in network_entities:
        cur.execute(
            "INSERT INTO network_entities (id, label, node_type, subtitle, date, source_url) VALUES (?, ?, ?, ?, ?, ?)",
            (ne["id"], ne["label"], ne["node_type"], ne.get("subtitle", ""), ne.get("date"), ne.get("source_url", "")),
        )

    for edge in network_edges:
        cur.execute(
            "INSERT INTO network_edges (source, target, relation) VALUES (?, ?, ?)",
            (edge["source"], edge["target"], edge["relation"]),
        )

    for f in sec_filings:
        cur.execute(
            """
            INSERT INTO sec_filings (id, form, filing_date, report_date, accession_number, primary_document, description, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f["id"],
                f["form"],
                f["filing_date"],
                f.get("report_date", ""),
                f["accession_number"],
                f["primary_document"],
                f.get("description", ""),
                f["url"],
            ),
        )

    for dq in data_quality_issues:
        cur.execute(
            """
            INSERT INTO data_quality_issues (entity_type, entity_name, field, issue, severity, source_url)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (dq["entity_type"], dq["entity_name"], dq["field"], dq["issue"], dq["severity"], dq.get("source_url", "")),
        )

    conn.commit()
    conn.close()


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            flat = {}
            for k in fieldnames:
                v = r.get(k)
                flat[k] = json.dumps(v) if isinstance(v, (list, dict)) else v
            writer.writerow(flat)


def build_all(
    root_dir: Path,
    cfg: dict[str, Any],
    raw_executives: list[dict[str, Any]],
    raw_locations: list[dict[str, Any]],
    wiki_data: dict[str, Any],
    wikidata: dict[str, Any],
    sec_data: dict[str, Any],
    fetch_manifest: list[dict[str, Any]],
) -> dict[str, Any]:
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    enrichment_cfg = cfg.get("enrichment", {})
    preferred = enrichment_cfg.get("preferred_provider", "auto")
    gemini_model = enrichment_cfg.get("gemini_model", "gemini-2.5-flash")

    deduped = dedupe_executives(raw_executives)
    issues: list[dict[str, Any]] = []
    enriched_execs: list[dict[str, Any]] = []

    for idx, rec in enumerate(deduped, start=1):
        rec["id"] = idx
        rec["last_verified"] = now_iso
        enriched, enrich_issues = enrich_executive(rec, preferred_provider=preferred, gemini_model=gemini_model)
        issues.extend(enrich_issues)

        # Audit missing fields transparently
        if not enriched.get("linkedin_url"):
            issues.append({
                "entity_type": "executive",
                "entity_name": enriched["name"],
                "field": "linkedin_url",
                "issue": "Not publicly listed on official leadership page (not guessed)",
                "severity": "info",
                "source_url": enriched["source_url"],
            })
        if not enriched.get("bio"):
            issues.append({
                "entity_type": "executive",
                "entity_name": enriched["name"],
                "field": "bio",
                "issue": "Biography missing from source page",
                "severity": "warning",
                "source_url": enriched["source_url"],
            })
        if not enriched.get("education"):
            issues.append({
                "entity_type": "executive",
                "entity_name": enriched["name"],
                "field": "education",
                "issue": "Education not stated in official biography",
                "severity": "info",
                "source_url": enriched["source_url"],
            })

        validated = Executive(**enriched).model_dump()
        enriched_execs.append(validated)

    locations = [
        OfficeLocation(id=idx, **loc).model_dump()
        for idx, loc in enumerate(raw_locations, start=1)
    ]

    filings = [
        SecFiling(id=idx, **f).model_dump()
        for idx, f in enumerate(sec_data.get("filings", []), start=1)
    ]

    raw_entities, raw_edges = build_network(cfg["company"]["name"], enriched_execs, wiki_data)
    network_entities = [NetworkEntity(**ne).model_dump() for ne in raw_entities]
    network_edges = [NetworkEdge(**ed).model_dump() for ed in raw_edges]

    kpis = [KPIItem(**k).model_dump() for k in build_kpis(cfg, wiki_data, sec_data, enriched_execs, locations)]

    engines_used = sorted({e["enrichment_engine"] for e in enriched_execs})
    primary_engine = "llm" if "llm" in engines_used else "rules"

    sec_meta = sec_data.get("meta", {})
    company_payload = CompanyPayload(
        name=cfg["company"]["name"],
        ticker=cfg["company"]["ticker"],
        exchange=cfg["company"]["exchange"],
        sec_cik=str(cfg["company"]["sec_cik"]).zfill(10),
        sic=str(sec_meta.get("sic", "")),
        sic_description=str(sec_meta.get("sic_description", "")),
        state_of_incorporation=str(sec_meta.get("state_of_incorporation", "")),
        founded_year=int(cfg["company"].get("founded_year", 2010)),
        hq_city=cfg["company"].get("hq_city", "New York City"),
        website=cfg["company"]["website"],
        description=wiki_data.get("extract") or "Cloud observability and security platform.",
        wikidata_id=wikidata.get("qid") or cfg["company"].get("wikidata_id"),
        kpis=kpis,
        last_refreshed=now_iso,
        enrichment_engine=primary_engine,
        extra={
            "acquisitions_count": len(wiki_data.get("acquisitions", [])),
            "partners_count": len(wiki_data.get("partners", [])),
            "wikidata_inception": wikidata.get("inception"),
            "wikidata_lei": wikidata.get("lei"),
        },
    ).model_dump()

    validated_issues = [DataQualityIssue(**dq).model_dump() for dq in issues]

    raw_insights = generate_insights(
        executives=enriched_execs,
        locations=locations,
        acquisitions=wiki_data.get("acquisitions", []),
        filings=filings,
        company_meta=company_payload,
        data_quality_issues=validated_issues,
        engine=primary_engine,
    )
    insights = [AIInsight(**ins).model_dump() for ins in raw_insights]

    products_services = [
        {"name": "Infrastructure Monitoring", "category": "Observability", "source_url": cfg["company"]["website"]},
        {"name": "Application Performance Monitoring (APM)", "category": "Observability", "source_url": cfg["company"]["website"]},
        {"name": "Log Management", "category": "Observability", "source_url": cfg["company"]["website"]},
        {"name": "Cloud Security Management", "category": "Security", "source_url": cfg["company"]["website"]},
        {"name": "LLM & AI Observability", "category": "AI", "source_url": cfg["company"]["website"]},
        {"name": "Digital Experience Monitoring", "category": "Observability", "source_url": cfg["company"]["website"]},
    ]

    # Diff leadership against previous snapshot
    data_dir = root_dir / "data"
    diff_report = run_diff(
        current=enriched_execs,
        snapshot_path=data_dir / "interim" / "previous_executives.json",
        output_path=data_dir / "leadership_changes.json",
    )

    # SQLite DB
    write_sqlite(
        db_path=root_dir / "database" / "company_intel.db",
        company=company_payload,
        executives=enriched_execs,
        locations=locations,
        products_services=products_services,
        network_entities=network_entities,
        network_edges=network_edges,
        sec_filings=filings,
        data_quality_issues=validated_issues,
    )

    # CSV & JSON exports in data/
    exec_fields = [
        "id", "name", "normalized_name", "title", "role_type", "is_founder",
        "is_c_suite", "is_board_member", "is_ceo", "department", "linkedin_url",
        "prior_companies", "investments", "education", "tenure_start", "enrichment_engine",
        "source_url", "last_verified",
    ]
    _write_csv(data_dir / "executives.csv", enriched_execs, exec_fields)
    _write_csv(
        data_dir / "locations.csv",
        locations,
        ["id", "city", "country", "region", "address", "lat", "lon", "is_hq", "hq_label"],
    )
    _write_csv(
        data_dir / "sec_filings.csv",
        filings,
        ["id", "form", "filing_date", "report_date", "accession_number", "primary_document", "url"],
    )

    (data_dir / "executives.json").write_text(json.dumps(enriched_execs, indent=2), encoding="utf-8")
    full_bundle = {
        "company": company_payload,
        "executives": enriched_execs,
        "locations": locations,
        "network": {"nodes": network_entities, "edges": network_edges},
        "sec_filings": filings,
        "insights": insights,
        "data_quality": {
            "last_refreshed": now_iso,
            "enrichment_engine": primary_engine,
            "total_executives": len(enriched_execs),
            "linkedin_coverage": sum(1 for e in enriched_execs if e.get("linkedin_url")),
            "issues": validated_issues,
        },
        "leadership_changes": diff_report,
        "fetch_manifest": fetch_manifest,
    }
    (data_dir / "company_intel.json").write_text(json.dumps(full_bundle, indent=2), encoding="utf-8")

    # Export dashboard data to web/data/
    web_data_dir = root_dir / "web" / "data"
    web_data_dir.mkdir(parents=True, exist_ok=True)
    for fname, payload in [
        ("company.json", company_payload),
        ("executives.json", enriched_execs),
        ("locations.json", locations),
        ("network.json", {"nodes": network_entities, "edges": network_edges}),
        ("sec_filings.json", filings),
        ("insights.json", insights),
        ("data_quality.json", full_bundle["data_quality"]),
        ("leadership_changes.json", diff_report),
        ("fetch_manifest.json", fetch_manifest),
    ]:
        (web_data_dir / fname).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return full_bundle
