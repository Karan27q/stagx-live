# Datadog, Inc. (`NASDAQ: DDOG`) — Automated Company Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/Automation-GitHub%20Actions-2088FF?logo=github-actions&logoColor=white)
![Netlify](https://img.shields.io/badge/Deploy-Netlify%20Static-00C7B7?logo=netlify&logoColor=white)
![Tests](https://img.shields.io/badge/Pytest-11%20Passed-10B981)

An end-to-end, config-driven company intelligence scraping, enrichment, auditing, and visualization platform built for **Datadog, Inc.** (`CIK: 0001561550` · `Wikidata: Q16248637`).

The platform collects verified public disclosures from Datadog's official website, Wikipedia, Wikidata, and SEC EDGAR; validates and deduplicates records into a normalized SQLite database; enriches executive profiles with strict source-grounding checks; tracks leadership changes across runs; and serves an interactive dark-theme observability dashboard as a zero-backend static site.

---

## Live Dataset Snapshot

| Metric | Value | Primary Source |
|---|---|---|
| **Company / Ticker** | Datadog, Inc. (`NASDAQ: DDOG`) | SEC EDGAR Submissions (`CIK 0001561550`) |
| **CEO & Co-Founder** | Olivier Pomel | Official Leadership Page |
| **Annual Revenue (FY2025)** | `$3.43B` | SEC EDGAR XBRL (`companyfacts` 10-K) |
| **GAAP Net Income (FY2025)** | `$107.7M` | SEC EDGAR XBRL (`companyfacts` 10-K) |
| **Global Employees** | `8,100 (2025)` | Wikipedia Infobox (Form 10-K ref) |
| **Leadership & Board** | `19` unique leaders (`10` Execs / `11` Board) | Official Leadership Page |
| **Official LinkedIn Coverage** | `17 / 19` (`2` unlisted, flagged in audit) | Official Leadership Page |
| **Global Offices** | `35` verified locations (`Global HQ: New York`, `European HQ: Paris`) | Official Contact Page |
| **SEC Filings Tracked** | `40` recent (`10-K`, `10-Q`, `8-K`, `DEF 14A`) | SEC EDGAR Submissions API |
| **Ecosystem Network** | `30` nodes (`19` acquisitions, `6` cloud partners, `2` investors, `2` founders) | Wikipedia + Official Bios |
| **Committed Enrichment Engine** | `rules` (deterministic fallback; optional Gemini LLM via `GEMINI_API_KEY`) | `processor/ai_enrich.py` |

---

## Architecture & Automation Flow

```mermaid
flowchart LR
    CFG["config/company.yaml"] --> SCRAPE["scraper/fetch_sources.py<br/>9 Public Endpoints + SHA-256 Manifest"]
    SCRAPE --> PARSE["scraper/parse_leadership.py & parse_sources.py<br/>BS4 + Wikipedia + Wikidata + SEC EDGAR"]
    PARSE --> ENRICH["processor/ai_enrich.py<br/>Gemini LLM or Rules + grounded() Check"]
    ENRICH --> DIFF["processor/diff_leadership.py<br/>leadership_changes.json"]
    DIFF --> BUILD["processor/build_database.py<br/>Dedupe + Pydantic v2 + Audit"]
    BUILD --> DB[("database/company_intel.db<br/>& data/*.csv, *.json")]
    BUILD --> WEB["web/data/*.json<br/>Static Dashboard (Netlify)"]
```

> **Status Note (On Hold):** Automated 24-hour (daily) scheduled scraping in `.github/workflows/refresh-data.yml` (`cron: "0 6 * * *"`) is currently **paused / on hold**. Manual triggering via GitHub Actions `workflow_dispatch` or local execution (`python run_pipeline.py --scrape`) remains available.

### Scheduled Refresh & Digest Flow (Currently On Hold)

```mermaid
sequenceDiagram
    participant Cron as GitHub Actions (0 6 * * * UTC)
    participant Pipe as run_pipeline.py --scrape
    participant Repo as Git Repo (web/data/*.json)
    participant Netlify as Netlify Static Site
    participant Digest as n8n / Zapier Digest (Optional)

    Cron->>Pipe: Run daily scrape & enrichment
    Pipe->>Repo: Commit updated DB, CSV, JSON & leadership_changes.json
    Repo-->>Netlify: Auto-deploy static web/ publish directory
    Repo-->>Digest: Trigger Slack/Email alert on new SEC filing or leadership diff
```

---

## Repository Structure

```text
datadog-intel/
├── config/
│   └── company.yaml                # Company identifiers, source URLs, HTTP & enrichment config
├── scraper/
│   ├── fetch_sources.py            # Multi-source fetcher + SHA-256 fetch_manifest.json
│   ├── parse_leadership.py         # Leadership & Board parser (dedupe-ready, official LinkedIn only)
│   └── parse_sources.py            # Offices, Wikipedia, Wikidata, and SEC EDGAR parsers
├── processor/
│   ├── schemas.py                  # Pydantic v2 models & validators
│   ├── ai_enrich.py                # Grounded enrichment (Gemini LLM + deterministic rules fallback)
│   ├── diff_leadership.py          # Snapshot comparison (added, removed, title_changed)
│   └── build_database.py           # Dedupe, data quality audit, SQLite, CSV/JSON & web/data exports
├── database/
│   └── company_intel.db            # Normalized SQLite database (8 tables)
├── data/
│   ├── executives.csv              # Flat CSV export of enriched executives
│   ├── locations.csv               # Global office locations CSV
│   ├── sec_filings.csv             # SEC filings CSV
│   ├── executives.json             # Enriched executives JSON
│   ├── company_intel.json          # Complete intelligence bundle
│   ├── leadership_changes.json     # Diff report from previous snapshot
│   └── interim/                    # Baseline snapshot for change detection
├── web/                            # Static publish directory for Netlify
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── data/*.json                 # Prebuilt static JSON consumed by the UI
├── tests/
│   └── test_pipeline.py            # 11 pytest verification & grounding tests
├── .github/workflows/
│   └── refresh-data.yml            # Daily cron (0 6 * * *) [ON HOLD / commented out] + manual workflow_dispatch
├── netlify.toml                    # Sets publish = "web"
├── requirements.txt
└── run_pipeline.py                 # CLI entrypoint: scrape -> parse -> enrich -> diff -> store -> export
```

---

## Data Sources

| Source | Endpoint / Target | Extracted Intelligence |
|---|---|---|
| **Datadog `robots.txt`** | `https://www.datadoghq.com/robots.txt` | Crawl compliance verification |
| **Datadog Leadership** | `https://www.datadoghq.com/about/leadership/` | Executives, Board of Directors, portraits, bios, official LinkedIn links |
| **Datadog Contact** | `https://www.datadoghq.com/about/contact/` | 35 global office addresses, HQ flags, Google Maps links |
| **Datadog Newsroom** | `https://www.datadoghq.com/newsroom/press-releases/` | Raw snapshot archived in fetch manifest |
| **Wikipedia REST & Parse API** | `Datadog` (`en.wikipedia.org`) | Summary, Infobox KPIs, 19 acquisitions table, cloud integrations |
| **Wikidata API** | `Q16248637` (discovered dynamically via `wikibase_item`) | Inception, website, LEI, cross-referenced identifiers |
| **SEC EDGAR Submissions** | `data.sec.gov/submissions/CIK0001561550.json` | SIC `7372`, state of incorporation (`NV`), 40 recent filings |
| **SEC EDGAR XBRL Facts** | `data.sec.gov/api/xbrl/companyfacts/CIK0001561550.json` | GAAP annual Revenue & Net Income (`10-K`) |

---

## Data Governance, LinkedIn Policy & AI Grounding

- **LinkedIn Policy (No Scraping, No Guessing)**:
  - LinkedIn URLs are collected **only** as published on Datadog's official leadership page.
  - Profiles without a published link (e.g., *David Galloreese*, *Dominic Phillips*) display **"Not publicly listed"** in the UI and are logged in `data_quality_issues` rather than guessed from names.
- **Source Grounding (`grounded()`)**:
  - Every extracted `prior_companies` and `investments` entity must appear verbatim in the source biography (`e.lower() in bio.lower()`). Any rejected LLM entity is logged as a warning in `data_quality_issues`.
  - Employer extraction explicitly excludes conference appearances (e.g., `AWS re:Invent`), acquirers (`acquisition by News Corp`), software projects (`VLC media player`), schools (`Harvard Business School`), and VC portfolio investments (`CrowdStrike`, `Snowflake`, `Dropbox` are separated into `investments`).
- **Degree Normalization**:
  - Dotted degree abbreviations are normalized longest-first (`M.B.A.` → `MBA`, `Ph.D.` → `PhD`, `B.S.` → `BS`, `B.A.` → `BA`) before matching so `M.B.A.` is never misclassified as `BA`.
- **Dual-Role Deduplication**:
  - Co-founders who sit on both the executive team and Board of Directors (*Olivier Pomel*, *Alexis Lê-Quôc*) are deduplicated on ASCII-folded `normalized_name` with merged `is_founder`, `is_c_suite`, `is_board_member`, and `is_ceo` flags.

---

## Dashboard Features (`web/`)

- **Header KPIs**: Revenue, Net Income, Employees, Ticker, CIK, Founded Year, Leadership Count, and Offices — hover for exact source and date.
- **Scraping & Automation Control Center**: Live raw fetch manifest (`status`, payload size, latency, SHA-256 hash, snapshot path), pipeline stage diagram, and `leadership_changes.json` diff monitor.
- **CEO Hero (`Olivier Pomel`)**: Portrait, founder/CEO/board badges, official LinkedIn CTA, grounded AI summary, full bio, prior employers, education, and expandable career timeline.
- **Leadership Grid & Profile Modal**: Live search, role chips (`All`, `Founders`, `C-Suite`, `Board`), department filter, sort controls, and full profile modal.
- **Org Hierarchy**: Collapsible tree grouped by Founders, C-Suite, and Board.
- **Analytics Charts (Chart.js)**: Department distribution, top prior-company pedigree, degree breakdown, and role/LinkedIn coverage.
- **Ecosystem Network Graph (D3.js v7)**: Interactive force-directed graph of Founders, Investors, 19 Acquisitions, and Cloud Partners with drag, hover tooltips, and type filters.
- **Global Offices Map (Leaflet)**: 35 office markers with highlighted Global & European HQs and clickable regional directory.
- **SEC Filings Timeline**: Filterable `10-K`, `10-Q`, `8-K`, and `DEF 14A` table with direct SEC EDGAR archive links.
- **Grounded AI Insights & Data Quality Audit**: Source-count tooltips and field-level audit log.

---

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the Pipeline

```bash
# Live scrape from all configured sources + process + export
python run_pipeline.py --scrape

# Re-process using the latest cached raw files in data/raw/
python run_pipeline.py
```

### 3. Run Verification Tests

```bash
python -m pytest -v
```

All **11 tests** in `tests/test_pipeline.py` validate:
- Non-empty names and titles for every executive
- Exactly one `is_ceo = True` record (*Olivier Pomel*)
- Zero duplicate `normalized_name` entries
- Valid `https://www.linkedin.com/...` or `null` LinkedIn URLs
- Strict bio grounding for all `prior_companies` and `investments`
- `M.B.A.` parsed as `MBA` (never `BA`)
- Row-count parity across SQLite (`company_intel.db`), CSV, JSON, and `web/data/*.json`
- Leadership diff detection (`added`, `removed`, `title_changed`) and department accuracy

### 4. Preview Dashboard Locally

```bash
python -m http.server 8000 --directory web
```

Open `http://localhost:8000` in your browser.

---

## Deployment & Environment Variables

- **Netlify Production (`web/`)**:
  - Configured via `netlify.toml` (`publish = "web"`). No build step or `.env` file is required in production because Netlify serves static assets and pre-generated `web/data/*.json`.
- **GitHub Actions (`.github/workflows/refresh-data.yml`)**:
  - **Daily Schedule (On Hold):** The `schedule` trigger (`0 6 * * *` UTC, every 24 hours) is currently commented out and paused. Uncomment it in `.github/workflows/refresh-data.yml` to resume automated daily runs.
  - **Manual Trigger:** `workflow_dispatch` remains active so the pipeline can still be run on demand from the GitHub Actions tab.
  - `GEMINI_API_KEY` (optional GitHub Actions Secret): enables Gemini enrichment (`enrichment_engine: "llm"`). When omitted, the pipeline runs with the deterministic rule engine (`enrichment_engine: "rules"`).

---

## Recent Changes

- **Paused Automated 24-Hour Scraping (On Hold):** Commented out the daily `schedule` (`cron: "0 6 * * *"`) trigger in `.github/workflows/refresh-data.yml` so data is no longer scraped automatically every 24 hours. Manual runs (`workflow_dispatch` and `python run_pipeline.py --scrape`) remain available.

---

## Known Limitations & Future Improvements

- **Age & Executive Compensation**: Not extracted from `DEF 14A` proxy HTML tables yet; left `null` rather than estimated.
- **Dynamic Geocoding**: Office coordinates use a curated city lookup table for the 35 official offices; adding an automatic geocoder with local caching would handle newly opened cities automatically.
- **Live Newsroom Feed**: Currently archived in `data/raw/`; parsing press release headlines would enrich the timeline further.
