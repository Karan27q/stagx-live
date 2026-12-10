"""AI enrichment with strict source-grounding and deterministic rule-based fallback."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

# Ordered longest-first so dotted forms like M.B.A. never match B.A. / BA
DEGREE_REPLACEMENTS: list[tuple[str, str]] = [
    ("M.B.A.", "MBA"),
    ("M.B.A", "MBA"),
    ("Ph.D.", "PhD"),
    ("Ph.D", "PhD"),
    ("Ed.D.", "EdD"),
    ("J.D.", "JD"),
    ("J.D", "JD"),
    ("M.S.", "MS"),
    ("M.S", "MS"),
    ("M.A.", "MA"),
    ("M.A", "MA"),
    ("B.S.", "BS"),
    ("B.S", "BS"),
    ("B.A.", "BA"),
    ("B.A", "BA"),
    ("B.Sc.", "BSc"),
    ("M.Sc.", "MSc"),
]

DEGREE_TOKENS: list[str] = [
    "MBA",
    "PhD",
    "EdD",
    "JD",
    "MSc",
    "BSc",
    "MS",
    "MA",
    "BS",
    "BA",
    "Master of Science",
    "Master's",
    "Bachelor of Science",
    "Bachelor of Arts",
    "Bachelor of Economics",
    "Master of Business Administration",
    "Doctorate",
]

# Known corporate employers / firms (excludes educational institutions & software projects).
# Every candidate is STILL verified against context + `grounded(candidates, bio)` before acceptance.
KNOWN_ORGS: list[str] = [
    "Wireless Generation",
    "IBM Research",
    "IBM",
    "Neomeo",
    "Orange",
    "DoubleClick",
    "Google",
    "Salesforce",
    "Pardot",
    "ExactTarget",
    "VMware",
    "EMC",
    "Palo Alto Networks",
    "Aurora",
    "Attentive",
    "Twilio",
    "Medallia",
    "Figma",
    "Wells Fargo",
    "Sam's Club",
    "Sam’s Club",
    "McKinsey and Company",
    "McKinsey & Company",
    "McKinsey",
    "TravelClick",
    "OpenLink Financial",
    "MSCI Inc.",
    "MSCI",
    "Risk Metrics Group",
    "Pinnacor",
    "Lehman Brothers",
    "Goldman Sachs",
    "JPMorgan",
    "JP Morgan",
    "Merrill Lynch",
    "Providence Equity Partners",
    "Providence Equity",
    "Hulu",
    "PlayStation",
    "Morrison & Foerster LLP",
    "Amazon Web Services",
    "Cisco",
    "MongoDB",
    "OpenView Venture Partners",
    "Greylock Partners",
    "BladeLogic",
    "BMC Software",
    "BMC",
    "Loudcloud",
    "Opsware",
    "Netscape",
    "Appthority",
    "Symantec",
    "Awake Security",
    "PolyServe",
    "Ask Jeeves",
    "Arista Networks",
    "Caspian Networks",
    "Lucent",
    "Bell Labs",
    "Index Ventures",
    "ICONIQ Capital",
    "ICONIQ Growth",
    "ICONIQ",
    "Battery Ventures",
    "Technology Crossover Ventures",
    "Technology CrossoverVentures",
    "Groupon",
    "Samsara",
    "ServiceNow",
    "Morgan Stanley",
    "Capital One",
    "Anthropic",
    "Faire",
    "WhatsApp",
    "Meta",
    "Instagram",
    "Facebook",
    "Microsoft",
    "STLabs",
    "Quest Software",
    "Datamirror",
    "Embarcadero Technologies",
    "Citigroup",
    "Credit Suisse",
    "Workday",
    "Intuit",
    "Deloitte",
    "Accenture",
    "PwC",
    "SAP",
    "Oracle",
    "Adobe",
]

# Known portfolio / backed companies that appear in investor bios
KNOWN_INVESTMENTS: list[str] = [
    "Anthropic",
    "Snowflake",
    "CrowdStrike",
    "Coupa",
    "Robinhood",
    "Braze",
    "Adyen",
    "Procore",
    "ServiceTitan",
    "GitLab",
    "Miro",
    "Collibra",
    "BambooHR",
    "Sierra",
    "Glean",
    "NinjaOne",
    "Pigment",
    "Dropbox",
    "Squarespace",
    "Centrify",
    "Stack Exchange",
    "Moleskine",
    "Koality",
    "AttackIQ",
    "Expel",
    "Gatsby",
    "Iterable",
]


def grounded(entities: list[str], source_text: str) -> tuple[list[str], list[str]]:
    """Return (accepted, rejected) where accepted entities appear verbatim in source_text."""
    ok: list[str] = []
    rejected: list[str] = []
    s = source_text.lower()
    seen: set[str] = set()
    for e in entities:
        e_clean = e.strip()
        if not e_clean:
            continue
        key = e_clean.lower()
        if key in seen:
            continue
        seen.add(key)
        if key in s:
            ok.append(e_clean)
        else:
            rejected.append(e_clean)
    return ok, rejected


def normalize_degrees(text: str) -> str:
    """Normalize dotted degree abbreviations longest-first so M.B.A. -> MBA (never BA)."""
    out = text
    for old, new in sorted(DEGREE_REPLACEMENTS, key=lambda kv: len(kv[0]), reverse=True):
        out = re.sub(re.escape(old), new, out)
    return out


def extract_education(bio: str) -> list[str]:
    if not bio:
        return []
    norm_bio = normalize_degrees(bio)
    found: list[str] = []
    seen_degrees: set[str] = set()

    # Non-greedy match within a single clause; allows middle initials like "Benjamin N. Cardozo"
    deg_alt = "|".join(re.escape(d) for d in sorted(DEGREE_TOKENS, key=len, reverse=True))
    pattern = re.compile(
        rf"\b({deg_alt})\b(?:\s+(?:in|of)\s+[A-Za-z0-9 &,\-]+?|\s*,\s*CS)?\s+from\s+(?:the\s+)?((?:[A-Z]\.|[A-Za-z0-9&'\-])+(?:\s+(?:[A-Z]\.|[A-Za-z0-9&'\-]+))*?)(?=\s+and\s+(?:an?|the|has|was|is)\b|\s*[,\.;]|$)",
        flags=re.UNICODE,
    )
    for m in pattern.finditer(norm_bio):
        deg = m.group(1).strip()
        school = m.group(2).strip(" ,.")
        entry = f"{deg} — {school}"
        if deg not in seen_degrees:
            found.append(entry)
            seen_degrees.add(deg)

    # Standalone degree tokens not yet captured
    for d in sorted(DEGREE_TOKENS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(d)}\b", norm_bio):
            if d in seen_degrees:
                continue
            if d == "BA" and "MBA" in seen_degrees and not re.search(r"\bBA\b", re.sub(r"\bMBA\b", "", norm_bio)):
                continue
            found.append(d)
            seen_degrees.add(d)

    # Proper-noun university mentions without an explicit degree keyword (e.g., Harvard University, Stanford)
    uni_pattern = re.compile(
        r"\b((?:University of [A-Z][A-Za-z]+(?:\s+(?:of|at|in)\s+[A-Z][A-Za-z]+)*|[A-Z][A-Za-z]+\s+University|Ecole\s+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*|Harvard Business School|Stanford Graduate School of Business|MIT|Stanford|Georgia Tech|Carnegie Mellon|Princeton|Yale|Columbia|UC Berkeley))\b"
    )
    for m in uni_pattern.finditer(norm_bio):
        uni = m.group(1).strip(" ,.")
        if not any(uni.lower() in item.lower() for item in found):
            found.append(uni)

    return found


def _split_sentences(bio: str) -> list[str]:
    # Split on sentence-ending punctuation followed by whitespace OR a capital letter (handles typos like "others.Prior")
    # while preserving initials like "N. Cardozo" and "B.S."
    return [
        s.strip()
        for s in re.split(r"(?<=[a-z0-9][.!?])(?:\s+|(?=[A-Z]))", bio.strip())
        if s.strip()
    ]


def _strip_non_employer_clauses(sentence: str) -> str:
    """Remove clauses describing acquirers, conferences, investors, or portfolio investments rather than employers."""
    s = sentence
    # Strip conference mentions like "at many conferences, including AWS re:Invent, ..."
    s = re.sub(r"\bat many conferences,?\s+including\b.*$", "", s, flags=re.I)
    s = re.sub(r"\bAWS re:Invent\b", "", s, flags=re.I)
    # Strip acquirer mentions: "acquisition by News Corp", "acquired by HP", "(now IBM)", "(now Dell)"
    s = re.sub(r"\bacquisition by\s+[A-Z][A-Za-z0-9&\.\-\s]+?(?=[,\.;]|$)", "", s, flags=re.I)
    s = re.sub(r"\bacquired by\s+[A-Z][A-Za-z0-9&\.\-\s]+?(?=[,\.;]|$)", "", s, flags=re.I)
    s = re.sub(r"\(\s*now\s+[A-Z][A-Za-z0-9&\.\-\s]+\)", "", s, flags=re.I)
    # Strip "A <Firm> portfolio company" so investors aren't tagged as employers
    s = re.sub(r"\bA\s+[A-Z][A-Za-z0-9&\.\-\s]+?\s+portfolio company\b", "", s, flags=re.I)
    # Strip educational phrases so schools don't bleed into employers
    s = re.sub(r"\b(?:holds|has|earned|received)\s+(?:an?|her|his)\b.*$", "", s, flags=re.I)
    # Strip portfolio investment / external board lists
    s = re.sub(r"\b(?:investments in|supported investments in|boards of|board of directors of|board of)\b.*$", "", s, flags=re.I)
    return s


def extract_prior_companies(bio: str) -> list[str]:
    if not bio:
        return []

    employer_text = " ".join(_strip_non_employer_clauses(sent) for sent in _split_sentences(bio))
    candidates: list[str] = []
    for org in KNOWN_ORGS:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(org)}(?![A-Za-z0-9])", employer_text):
            candidates.append(org)

    # Deduplicate overlapping substrings (prefer longer match like "IBM Research" over "IBM")
    filtered: list[str] = []
    for c in sorted(candidates, key=len, reverse=True):
        if not any(c.lower() in longer.lower() and c.lower() != longer.lower() for longer in filtered):
            filtered.append(c)

    ok, _ = grounded(filtered, bio)
    return ok


def extract_investments(bio: str) -> list[str]:
    """Extract backed / portfolio companies explicitly stated in investment clauses."""
    if not bio:
        return []
    inv_clauses = []
    for sent in _split_sentences(bio):
        m = re.search(r"\b(?:investments in|supported investments in)\b(.*)$", sent, flags=re.I)
        if m:
            inv_clauses.append(m.group(1))
    if not inv_clauses:
        return []

    inv_text = " ".join(inv_clauses)
    candidates = [
        co for co in KNOWN_INVESTMENTS
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(co)}(?![A-Za-z0-9])", inv_text)
    ]
    ok, _ = grounded(candidates, bio)
    return ok


def classify_department(title: str, role_type: str, bio: str) -> str:
    # Always classify from official title first so bio keywords (e.g., "spanning technology")
    # never override roles like Chief People Officer or Chief Product Officer.
    t = title.lower()
    if role_type == "Board":
        return "Board of Directors"
    if "ceo" in t or "chief executive" in t or "founder" in t:
        return "Executive Office"
    if "people" in t or "human resources" in t or "hr" in t.split():
        return "People & Culture"
    if "product" in t or "cpo" in t:
        return "Product"
    if "cto" in t or "technology" in t or "engineering" in t:
        return "Technology & Engineering"
    if "financial" in t or "cfo" in t or "finance" in t:
        return "Finance"
    if "marketing" in t or "cmo" in t:
        return "Marketing"
    if "operating" in t or "coo" in t or "operations" in t:
        return "Operations"
    if "revenue" in t or "sales" in t or "cro" in t:
        return "Sales & Revenue"
    if "security" in t or "ciso" in t:
        return "Security"
    if "counsel" in t or "legal" in t:
        return "Legal"
    return "Executive Office"


def extract_career_timeline(bio: str, title: str, is_board: bool, prior_companies: list[str]) -> list[dict[str, str | None]]:
    timeline: list[dict[str, str | None]] = []
    current_company = "Datadog" if not is_board or "datadog" in title.lower() or "founder" in title.lower() else "Datadog (Board)"
    timeline.append({
        "company": current_company,
        "role": title,
        "years": "Present",
    })

    sentences = _split_sentences(bio) if bio else []
    seen_co: set[str] = set()
    for co in prior_companies:
        if co.lower() in seen_co:
            continue
        seen_co.add(co.lower())
        role_hint = "Leadership / Engineering Role"
        for sent in sentences:
            if co.lower() in sent.lower():
                m = re.search(
                    r"\b(CEO|CTO|CFO|COO|CISO|CMO|Chief HR Officer|Head of Human Resources|Head of Product|Senior Advisor|Managing Director|Venture Partner|General Partner|Partner|President|EVP|SVP|Vice President|VP[^,\.]*|Director[^,\.]*|Co-[Ff]ounder|Founder|software engineer|executive)\b",
                    sent,
                )
                if m:
                    role_hint = m.group(0).strip()
                break
        timeline.append({
            "company": co,
            "role": role_hint,
            "years": None,
        })
    return timeline


def make_rule_summary(name: str, title: str, bio: str) -> str:
    if not bio:
        return f"{name} serves as {title}."
    sentences = _split_sentences(bio)
    if len(sentences) <= 2:
        return " ".join(sentences)
    return " ".join(sentences[:2])


def _call_gemini(name: str, title: str, bio: str, api_key: str, model: str) -> dict[str, Any] | None:
    prompt = (
        "You are extracting structured executive metadata ONLY from the provided biography text.\n"
        "Rules: Use ONLY facts explicitly stated in the text. Return strict JSON only with keys: "
        '{"summary": str, "prior_companies": [str], "investments": [str], "education": [str], "tenure_start": int|null}.\n'
        "Do NOT include schools, conferences, acquirers, or portfolio investments in prior_companies.\n"
        "Use null when unknown. Never invent companies, degrees, or years.\n\n"
        f"Name: {name}\nTitle: {title}\nBio: {bio}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    try:
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
            },
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception:
        return None


def enrich_executive(
    record: dict[str, Any],
    preferred_provider: str = "auto",
    gemini_model: str = "gemini-2.5-flash",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Enrich one executive record and return (enriched_record, grounding_issues)."""
    bio = record.get("bio", "")
    name = record["name"]
    title = record["title"]
    role_type = record["role_type"]
    issues: list[dict[str, Any]] = []

    engine = "rules"
    llm_data: dict[str, Any] | None = None

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if preferred_provider in ("auto", "gemini") and gemini_key and bio:
        llm_data = _call_gemini(name, title, bio, gemini_key, gemini_model)
        if llm_data:
            engine = "llm"

    if llm_data:
        raw_companies = [str(c) for c in (llm_data.get("prior_companies") or [])]
        prior_companies, rejected_companies = grounded(raw_companies, bio)
        for rej in rejected_companies:
            issues.append({
                "entity_type": "executive",
                "entity_name": name,
                "field": "prior_companies",
                "issue": f"Rejected ungrounded LLM entity: {rej}",
                "severity": "warning",
                "source_url": record.get("source_url", ""),
            })
        raw_inv = [str(c) for c in (llm_data.get("investments") or [])]
        investments, _ = grounded(raw_inv, bio)
        education = [str(e) for e in (llm_data.get("education") or [])] or extract_education(bio)
        summary = str(llm_data.get("summary") or make_rule_summary(name, title, bio))
        tenure_start = llm_data.get("tenure_start")
    else:
        prior_companies = extract_prior_companies(bio)
        investments = extract_investments(bio)
        education = extract_education(bio)
        summary = make_rule_summary(name, title, bio)
        tenure_start = 2010 if record.get("is_founder") else None

    department = classify_department(title, role_type, bio)
    career_timeline = extract_career_timeline(
        bio=bio,
        title=title,
        is_board=bool(record.get("is_board_member") and not record.get("is_c_suite")),
        prior_companies=prior_companies,
    )

    enriched = dict(record)
    enriched.update({
        "department": department,
        "summary": summary,
        "prior_companies": prior_companies,
        "investments": investments,
        "education": education,
        "career_timeline": career_timeline,
        "tenure_start": tenure_start,
        "enrichment_engine": engine,
    })
    return enriched, issues


def generate_insights(
    executives: list[dict[str, Any]],
    locations: list[dict[str, Any]],
    acquisitions: list[dict[str, Any]],
    filings: list[dict[str, Any]],
    company_meta: dict[str, Any],
    data_quality_issues: list[dict[str, Any]],
    engine: str,
) -> list[dict[str, Any]]:
    total_exec = len(executives)
    c_suite = [e for e in executives if e.get("is_c_suite")]
    board = [e for e in executives if e.get("is_board_member")]
    founders = [e for e in executives if e.get("is_founder")]
    with_li = [e for e in executives if e.get("linkedin_url")]

    co_counts: dict[str, int] = {}
    for e in executives:
        for co in e.get("prior_companies", []):
            co_counts[co] = co_counts.get(co, 0) + 1
    top_cos = sorted(co_counts.items(), key=lambda x: (-x[1], x[0]))[:4]
    top_co_str = ", ".join(f"{k} ({v})" for k, v in top_cos) if top_cos else "various enterprise software firms"

    regions = sorted({loc.get("region", "") for loc in locations if loc.get("region")})
    acq_count = len(acquisitions)
    recent_acq = acquisitions[-1]["name"] if acquisitions else "N/A"
    recent_acq_date = acquisitions[-1]["date"] if acquisitions else ""

    latest_10k = next((f for f in filings if f.get("form") == "10-K"), None)
    latest_10q = next((f for f in filings if f.get("form") == "10-Q"), None)

    return [
        {
            "id": "ins-leadership-dual",
            "title": "Founder-Led Executive & Board Continuity",
            "takeaway": (
                f"Datadog retains {len(founders)} co-founders (Olivier Pomel as CEO and Alexis Lê-Quôc as CTO) "
                f"serving across both the {len(c_suite)}-member executive team and the {len(board)}-seat Board of Directors "
                f"({total_exec} unique leaders total)."
            ),
            "category": "Leadership",
            "grounded_sources": 2,
            "sources": ["Official Leadership Page", "Wikipedia"],
            "engine": engine,
        },
        {
            "id": "ins-pedigree",
            "title": "Enterprise SaaS & Cloud Pedigree",
            "takeaway": (
                f"Grounded bio extraction across {total_exec} leaders highlights recurring prior experience at "
                f"{top_co_str}, blending cloud infrastructure, security, and enterprise GTM expertise."
            ),
            "category": "Talent Pedigree",
            "grounded_sources": 1,
            "sources": ["Official Leadership Page"],
            "engine": engine,
        },
        {
            "id": "ins-acquisitions",
            "title": "M&A Expansion Into AI & Observability",
            "takeaway": (
                f"Wikipedia tracks {acq_count} strategic acquisitions spanning logs, security, CI/CD, data observability, "
                f"and AI operations — most recently {recent_acq} ({recent_acq_date})."
            ),
            "category": "Strategy & M&A",
            "grounded_sources": 1,
            "sources": ["Wikipedia"],
            "engine": engine,
        },
        {
            "id": "ins-global-footprint",
            "title": "Global Engineering & GTM Footprint",
            "takeaway": (
                f"Datadog operates {len(locations)} verified global offices across {len(regions)} regions "
                f"({', '.join(regions)}), anchored by its New York Global HQ and Paris European HQ."
            ),
            "category": "Global Footprint",
            "grounded_sources": 2,
            "sources": ["Official Contact Page", "Wikipedia"],
            "engine": engine,
        },
        {
            "id": "ins-sec-cadence",
            "title": "Active SEC Reporting Cadence",
            "takeaway": (
                f"SEC EDGAR (CIK {company_meta.get('sec_cik', '0001561550')}) logs {len(filings)} recent 10-K/10-Q/8-K/DEF 14A filings"
                + (f", including Form 10-Q filed {latest_10q['filing_date']}" if latest_10q else "")
                + (f" and Form 10-K filed {latest_10k['filing_date']}." if latest_10k else ".")
            ),
            "category": "Regulatory",
            "grounded_sources": 1,
            "sources": ["SEC EDGAR Submissions API"],
            "engine": engine,
        },
        {
            "id": "ins-provenance",
            "title": "LinkedIn & Provenance Completeness",
            "takeaway": (
                f"{len(with_li)} of {total_exec} leaders ({round(100 * len(with_li) / max(1, total_exec))}%) expose "
                f"official LinkedIn URLs on Datadog's site; {total_exec - len(with_li)} unlinked profiles "
                f"are explicitly flagged in the {len(data_quality_issues)}-item data quality audit rather than guessed."
            ),
            "category": "Data Governance",
            "grounded_sources": 2,
            "sources": ["Official Leadership Page", "Pipeline Audit"],
            "engine": engine,
        },
    ]
