"""Parse Datadog official leadership and board of directors HTML."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup


def normalize_name(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-z0-9\s]", "", ascii_name.lower().strip())
    return re.sub(r"\s+", " ", cleaned)


def _clean_text(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _valid_linkedin(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if "linkedin.com/" not in url.lower():
        return None
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    if url.startswith("https://linkedin.com/"):
        url = "https://www.linkedin.com/" + url[len("https://linkedin.com/"):]
    return url


def parse_leadership_html(html: str, source_url: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict[str, Any]] = []

    section_configs = [
        ("leadership", "C-Suite", True, False),
        ("directors", "Board", False, True),
    ]

    for sec_id, default_role_type, is_c_suite, is_board in section_configs:
        sec = soup.find("section", id=sec_id)
        if not sec:
            continue

        for box in sec.select("div.team-box"):
            name_el = box.select_one("h2.card-title")
            title_el = box.select_one("p.title-co")
            bio_el = box.select_one("p.card-text")
            img_el = box.select_one("img.contact-img")
            li_el = box.select_one('a[href*="linkedin.com"]')

            name = _clean_text(name_el.get_text() if name_el else "")
            title = _clean_text(title_el.get_text() if title_el else "")
            bio = _clean_text(bio_el.get_text(" ") if bio_el else "")
            photo_url = img_el.get("src") if img_el else None
            linkedin_url = _valid_linkedin(li_el.get("href") if li_el else None)

            if not name:
                continue

            title_upper = title.upper()
            # Only Datadog executive section titles denote Datadog's CEO & Founders
            # (Board bios often say "Founder & CEO, OtherCompany").
            is_founder = bool(is_c_suite and ("FOUNDER" in title_upper or "founding datadog" in bio.lower()))
            is_ceo = bool(
                is_c_suite
                and (re.search(r"\bCEO\b", title_upper) or "CHIEF EXECUTIVE OFFICER" in title_upper)
            )

            role_type = default_role_type
            if is_founder and is_c_suite:
                role_type = "Founder"

            records.append(
                {
                    "name": name,
                    "normalized_name": normalize_name(name),
                    "title": title or ("Board Member" if is_board else "Executive"),
                    "role_type": role_type,
                    "is_founder": is_founder,
                    "is_c_suite": is_c_suite,
                    "is_board_member": is_board,
                    "is_ceo": is_ceo,
                    "photo_url": photo_url,
                    "bio": bio,
                    "linkedin_url": linkedin_url,
                    "source_url": source_url,
                    "section": sec_id,
                }
            )

    return records


def parse_leadership_file(path: Path, source_url: str) -> list[dict[str, Any]]:
    return parse_leadership_html(path.read_text(encoding="utf-8"), source_url=source_url)
