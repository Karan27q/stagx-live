"""Parse offices, Wikipedia, Wikidata, and SEC EDGAR raw files into structured dicts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

# Verified city coordinates for Leaflet map plotting of Datadog global offices
CITY_COORDS: dict[str, tuple[float, float, str]] = {
    "New York": (40.7575, -73.9897, "USA"),
    "Paris": (48.8768, 2.3404, "France"),
    "Bellevue": (47.6177, -122.2015, "USA"),
    "Boston": (42.3563, -71.0528, "USA"),
    "Chicago": (41.8794, -87.6435, "USA"),
    "Denver": (39.7445, -104.9905, "USA"),
    "Pittsburgh": (40.4567, -79.9142, "USA"),
    "San Francisco": (37.7905, -122.3965, "USA"),
    "Mexico City": (19.4408, -99.1886, "Mexico"),
    "São Paulo": (-23.6114, -46.6968, "Brazil"),
    "Amsterdam": (52.3649, 4.8965, "Netherlands"),
    "Bordeaux": (44.8473, -0.5764, "France"),
    "Copenhagen": (55.6838, 12.5718, "Denmark"),
    "Dubai": (25.0706, 55.1404, "UAE"),
    "Dublin": (53.3489, -6.2432, "Ireland"),
    "Grenoble": (45.1885, 5.7160, "France"),
    "Hamburg": (53.5539, 9.9911, "Germany"),
    "Lisboa": (38.7253, -9.1500, "Portugal"),
    "London": (51.5208, -0.1021, "UK"),
    "Lyon": (45.7604, 4.8559, "France"),
    "Madrid": (40.4168, -3.7038, "Spain"),
    "Montpellier": (43.6119, 3.8772, "France"),
    "Nantes": (47.2116, -1.5476, "France"),
    "Sophia Antipolis": (43.6164, 7.0552, "France"),
    "Stockholm": (59.3389, 18.0757, "Sweden"),
    "Tel Aviv-Yafo": (32.0715, 34.7937, "Israel"),
    "Bengaluru": (12.9507, 77.6426, "India"),
    "Jakarta": (-6.2286, 106.8091, "Indonesia"),
    "Melbourne": (-37.8099, 144.9693, "Australia"),
    "Mumbai": (19.0653, 72.8681, "India"),
    "Osaka": (34.7059, 135.4959, "Japan"),
    "Seoul": (37.4995, 127.0329, "South Korea"),
    "Singapore": (1.2953, 103.8562, "Singapore"),
    "Sydney": (-33.8647, 151.2016, "Australia"),
    "Tokyo": (35.6797, 139.7647, "Japan"),
}


def _strip_wiki_markup(text: str) -> str:
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"<ref[^/>]*/>", "", text)
    text = re.sub(r"\{\{(?:increase|decrease|steady)\}\}", "", text, flags=re.I)
    text = re.sub(r"\{\{US\$\|([^|}]+)(?:\|[^}]*)?\}\}", r"$\1", text, flags=re.I)
    text = re.sub(r"\{\{nowrap\|([^}]+)\}\}", r"\1", text, flags=re.I)
    text = re.sub(r"\[\[([^|\]]+\|)?([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_offices_html(html: str, source_url: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    by_city: dict[str, dict[str, Any]] = {}

    for h4 in soup.find_all("h4"):
        city = re.sub(r"\s+", " ", h4.get_text(strip=True))
        a = h4.find_next_sibling("a")
        if not a or "maps" not in a.get("href", "").lower():
            continue

        h3 = h4.find_previous("h3")
        region_raw = re.sub(r"\s+", " ", h3.get_text(strip=True)) if h3 else "Global"
        address = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        maps_url = a.get("href", "")

        is_hq = "headquarters" in region_raw.lower()
        hq_label = region_raw if is_hq else None
        region = "North America" if region_raw == "Global Headquarters" else (
            "Europe/Middle East" if region_raw == "European Headquarters" else region_raw
        )

        lat, lon, country = CITY_COORDS.get(city, (0.0, 0.0, ""))
        existing = by_city.get(city)
        if existing:
            if is_hq:
                existing["is_hq"] = True
                existing["hq_label"] = hq_label
            if not is_hq and existing["region"] in ("Global Headquarters", "European Headquarters"):
                existing["region"] = region
        else:
            by_city[city] = {
                "city": city,
                "country": country,
                "region": region,
                "address": address,
                "maps_url": maps_url,
                "lat": lat,
                "lon": lon,
                "is_hq": is_hq,
                "hq_label": hq_label,
                "source_url": source_url,
            }

    return list(by_city.values())


def parse_wikipedia(summary_json: str, wikitext_json: str, source_url: str) -> dict[str, Any]:
    summary = json.loads(summary_json) if summary_json else {}
    wt_data = json.loads(wikitext_json) if wikitext_json else {}
    wikitext = wt_data.get("parse", {}).get("wikitext", {}).get("*", "")

    infobox: dict[str, str] = {}
    ib_match = re.search(r"\{\{Infobox company(.*?)\n\}\}", wikitext, flags=re.S | re.I)
    if ib_match:
        for line in ib_match.group(1).splitlines():
            if line.strip().startswith("|") and "=" in line:
                k, v = line.strip()[1:].split("=", 1)
                infobox[k.strip()] = _strip_wiki_markup(v)

    # Parse acquisitions table
    acquisitions: list[dict[str, str]] = []
    acq_sec = re.search(r"===\s*Acquisitions\s*===(.*?)(?:\n==|\Z)", wikitext, flags=re.S | re.I)
    if acq_sec:
        rows = re.split(r"\n\|-", acq_sec.group(1))
        for row in rows[1:]:
            cols = [c.strip() for c in re.split(r"\n\|", row.strip()) if c.strip()]
            # First col might still start with '|'
            if cols and cols[0].startswith("|"):
                cols[0] = cols[0][1:].strip()
            if len(cols) >= 3:
                date_str = _strip_wiki_markup(cols[0])
                name_str = _strip_wiki_markup(cols[1])
                val_str = _strip_wiki_markup(cols[2])
                if name_str and not name_str.startswith("!"):
                    acquisitions.append({
                        "date": date_str,
                        "name": name_str,
                        "description": val_str,
                        "source_url": source_url,
                    })

    # Cloud & tech partners grounded in wikitext
    partner_candidates = [
        "Amazon Web Services",
        "Microsoft Azure",
        "Google Cloud Platform",
        "Red Hat OpenShift",
        "VMware",
        "OpenStack",
    ]
    partners = [p for p in partner_candidates if p.lower() in wikitext.lower()]

    return {
        "title": summary.get("title", "Datadog"),
        "extract": summary.get("extract", ""),
        "wikibase_item": summary.get("wikibase_item"),
        "infobox": infobox,
        "acquisitions": acquisitions,
        "partners": partners,
        "source_url": source_url,
    }


def parse_wikidata(wikidata_json: str, qid: str) -> dict[str, Any]:
    if not wikidata_json:
        return {}
    data = json.loads(wikidata_json)
    entity = data.get("entities", {}).get(qid, {})
    claims = entity.get("claims", {})

    def _first_time(prop: str) -> str | None:
        arr = claims.get(prop, [])
        if arr:
            val = arr[0].get("mainsnak", {}).get("datavalue", {}).get("value", {})
            if isinstance(val, dict) and "time" in val:
                return val["time"].lstrip("+")[:10]
        return None

    def _first_str(prop: str) -> str | None:
        arr = claims.get(prop, [])
        if arr:
            val = arr[0].get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(val, str):
                return val
        return None

    return {
        "qid": qid,
        "label": entity.get("labels", {}).get("en", {}).get("value"),
        "description": entity.get("descriptions", {}).get("en", {}).get("value"),
        "inception": _first_time("P571"),
        "official_website": _first_str("P856"),
        "ticker_symbol": _first_str("P249") or _first_str("P946"),
        "cik": _first_str("P5531"),
        "lei": _first_str("P1278"),
        "source_url": f"https://www.wikidata.org/wiki/{qid}",
    }


def parse_sec_edgar(
    submissions_json: str,
    companyfacts_json: str | None,
    cik: str,
) -> dict[str, Any]:
    if not submissions_json:
        return {"filings": [], "meta": {}, "xbrl": {}}

    sub = json.loads(submissions_json)
    recent = sub.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    filing_dates = recent.get("filingDate", [])
    report_dates = recent.get("reportDate", [])
    accessions = recent.get("accessionNumber", [])
    primary_docs = recent.get("primaryDocument", [])
    descriptions = recent.get("primaryDocDescription", [])

    cik_int = str(int(cik))
    target_forms = {"10-K", "10-Q", "8-K", "DEF 14A"}
    filings: list[dict[str, Any]] = []

    for i, form in enumerate(forms):
        if form not in target_forms:
            continue
        acc = accessions[i] if i < len(accessions) else ""
        acc_nodash = acc.replace("-", "")
        doc = primary_docs[i] if i < len(primary_docs) else ""
        doc_url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
            if acc_nodash and doc
            else f"https://www.sec.gov/edgar/browse/?CIK={cik}"
        )
        filings.append(
            {
                "form": form,
                "filing_date": filing_dates[i] if i < len(filing_dates) else "",
                "report_date": report_dates[i] if i < len(report_dates) else "",
                "accession_number": acc,
                "primary_document": doc,
                "description": descriptions[i] if i < len(descriptions) else form,
                "url": doc_url,
            }
        )
        if len(filings) >= 40:
            break

    xbrl_metrics: dict[str, Any] = {}
    if companyfacts_json:
        try:
            facts = json.loads(companyfacts_json).get("facts", {}).get("us-gaap", {})
            for tag, key in [
                ("RevenueFromContractWithCustomerExcludingAssessedTax", "revenue"),
                ("Revenues", "revenue_alt"),
                ("NetIncomeLoss", "net_income"),
            ]:
                units = facts.get(tag, {}).get("units", {}).get("USD", [])
                annual = [u for u in units if u.get("form") == "10-K" and u.get("fp") == "FY"]
                if annual:
                    latest = sorted(annual, key=lambda x: x.get("end", ""))[-1]
                    xbrl_metrics[key] = {
                        "val": latest.get("val"),
                        "end": latest.get("end"),
                        "filed": latest.get("filed"),
                        "fy": latest.get("fy"),
                    }
        except json.JSONDecodeError:
            pass

    return {
        "meta": {
            "name": sub.get("name"),
            "cik": sub.get("cik", cik),
            "sic": sub.get("sic"),
            "sic_description": sub.get("sicDescription"),
            "tickers": sub.get("tickers", []),
            "exchanges": sub.get("exchanges", []),
            "state_of_incorporation": sub.get("stateOfIncorporation"),
            "fiscal_year_end": sub.get("fiscalYearEnd"),
            "source_url": f"https://data.sec.gov/submissions/CIK{cik}.json",
        },
        "filings": filings,
        "xbrl": xbrl_metrics,
    }
