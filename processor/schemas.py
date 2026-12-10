"""Pydantic v2 data models for the Datadog Company Intelligence Platform."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


class CareerStep(BaseModel):
    company: str
    role: str
    years: str | None = None


class Executive(BaseModel):
    id: int
    name: str = Field(min_length=1)
    normalized_name: str = Field(min_length=1)
    title: str = Field(min_length=1)
    role_type: Literal["Founder", "C-Suite", "Board"]
    is_founder: bool = False
    is_c_suite: bool = False
    is_board_member: bool = False
    is_ceo: bool = False
    department: str
    photo_url: str | None = None
    bio: str = ""
    linkedin_url: str | None = None
    summary: str = ""
    prior_companies: list[str] = Field(default_factory=list)
    investments: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    career_timeline: list[CareerStep] = Field(default_factory=list)
    tenure_start: int | None = None
    age: int | None = None
    compensation_usd: float | None = None
    enrichment_engine: Literal["llm", "rules"] = "rules"
    source_url: str
    last_verified: str

    @field_validator("linkedin_url")
    @classmethod
    def check_linkedin_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not v.startswith("https://www.linkedin.com/"):
            raise ValueError(f"Invalid linkedin_url: {v}")
        return v


class OfficeLocation(BaseModel):
    id: int
    city: str
    country: str = ""
    region: str
    address: str
    maps_url: str
    lat: float
    lon: float
    is_hq: bool = False
    hq_label: str | None = None
    source_url: str


class SecFiling(BaseModel):
    id: int
    form: str
    filing_date: str
    report_date: str = ""
    accession_number: str
    primary_document: str
    description: str = ""
    url: str


class NetworkEntity(BaseModel):
    id: str
    label: str
    node_type: Literal["Company", "Founder", "Investor", "Acquisition", "Partner"]
    subtitle: str = ""
    date: str | None = None
    source_url: str = ""


class NetworkEdge(BaseModel):
    source: str
    target: str
    relation: str


class DataQualityIssue(BaseModel):
    entity_type: str
    entity_name: str
    field: str
    issue: str
    severity: Literal["info", "warning", "error"] = "info"
    source_url: str = ""


class KPIItem(BaseModel):
    key: str
    label: str
    value: str
    subtext: str = ""
    source: str
    as_of: str


class AIInsight(BaseModel):
    id: str
    title: str
    takeaway: str
    category: str
    grounded_sources: int
    sources: list[str] = Field(default_factory=list)
    engine: Literal["llm", "rules"] = "rules"


class CompanyPayload(BaseModel):
    name: str
    ticker: str
    exchange: str
    sec_cik: str
    sic: str = ""
    sic_description: str = ""
    state_of_incorporation: str = ""
    founded_year: int = 2010
    hq_city: str = "New York City"
    website: str
    description: str
    wikidata_id: str | None = None
    kpis: list[KPIItem] = Field(default_factory=list)
    last_refreshed: str
    enrichment_engine: Literal["llm", "rules"] = "rules"
    extra: dict[str, Any] = Field(default_factory=dict)
