"""Pydantic v2 request/response schemas."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Role = Literal["ANALYST", "ADMIN"]
FlowType = Literal["EXPORT", "IMPORT"]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320, examples=["analyst@tradenexus.io"])
    password: str = Field(min_length=8, max_length=128, examples=["StrongPass123"])

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_RE.match(value):
            raise ValueError("must be a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("must contain at least one letter and one digit")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320, examples=["analyst@tradenexus.io"])
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: Role
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut


class CountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    iso2: str
    iso3: str
    name: str
    region: str


class CommodityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hs_code: str
    description: str
    chapter: str


class FlowOut(BaseModel):
    id: int
    year: int
    month: int
    reporter_iso: str
    partner_iso: str
    flow: FlowType
    hs_code: str
    value_usd: float
    quantity: float | None
    quantity_unit: str | None


class PaginatedFlows(BaseModel):
    items: list[FlowOut]
    page: int
    page_size: int
    total: int
    pages: int
    has_next: bool
    sort: str


class TopPartnerItem(BaseModel):
    rank: int
    partner_iso: str
    partner_name: str
    region: str
    total_value_usd: float
    total_quantity: float | None
    flow_count: int
    share_pct: float


class TopPartnersResponse(BaseModel):
    reporter: str
    year: int
    flow: FlowType
    total_value_usd: float
    partner_count: int
    limit: int
    items: list[TopPartnerItem]


class MonthlyBalance(BaseModel):
    month: int
    exports_usd: float
    imports_usd: float
    balance_usd: float


class TradeBalanceResponse(BaseModel):
    reporter: str
    year: int
    exports_usd: float
    imports_usd: float
    balance_usd: float
    total_trade_usd: float
    balance_status: Literal["SURPLUS", "DEFICIT", "BALANCED"]
    partner_count: int
    monthly: list[MonthlyBalance]


class GrowthPoint(BaseModel):
    year: int
    value_usd: float
    previous_value_usd: float | None
    yoy_pct: float | None


class GrowthResponse(BaseModel):
    reporter: str
    partner: str | None
    flow: FlowType
    first_year: int | None
    last_year: int | None
    first_value_usd: float
    last_value_usd: float
    latest_yoy_pct: float | None
    cagr_pct: float | None
    total_growth_pct: float | None
    years_count: int
    series: list[GrowthPoint]


class ConcentrationPartner(BaseModel):
    rank: int
    partner_iso: str
    partner_name: str
    value_usd: float
    share_pct: float


class ConcentrationResponse(BaseModel):
    reporter: str
    year: int
    flow: FlowType
    total_value_usd: float
    partner_count: int
    hhi: float
    effective_partners: float
    interpretation: Literal["DIVERSIFIED", "MODERATELY_CONCENTRATED", "HIGHLY_CONCENTRATED"]
    top_partners: list[ConcentrationPartner]


class CommodityMixItem(BaseModel):
    rank: int
    hs_code: str
    description: str
    chapter: str
    value_usd: float
    share_pct: float
    cumulative_share_pct: float
    flow_count: int


class CommodityMixResponse(BaseModel):
    reporter: str
    year: int
    flow: FlowType
    total_value_usd: float
    commodity_count: int
    items: list[CommodityMixItem]


Quadrant = Literal["STAR", "EMERGING", "CORE", "WATCH", "NEW"]


class OpportunityItem(BaseModel):
    partner_iso: str
    partner_name: str
    current_value_usd: float
    previous_value_usd: float
    delta_usd: float
    growth_pct: float | None
    share_pct: float
    quadrant: Quadrant


class OpportunityCounts(BaseModel):
    STAR: int = 0
    EMERGING: int = 0
    CORE: int = 0
    WATCH: int = 0
    NEW: int = 0


class OpportunitiesResponse(BaseModel):
    reporter: str
    year: int
    comparison_year: int
    flow: FlowType
    total_value_usd: float
    growth_threshold_pct: float
    share_threshold_pct: float
    counts: OpportunityCounts
    movers: list[OpportunityItem]


class CachedRankingItem(BaseModel):
    rank: int
    partner_iso: str
    total_value_usd: float
    total_quantity: float | None
    flow_count: int
    share_pct: float


class CachedRankingResponse(BaseModel):
    backend: str
    view: str
    reporter: str
    year: int
    flow: FlowType
    total_value_usd: float
    items: list[CachedRankingItem]


class IngestionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    file_checksum: str
    row_count: int
    loaded_count: int
    skipped_count: int
    status: str
    error_message: str | None
    started_at: datetime
    loaded_at: datetime | None


class IngestionRunsResponse(BaseModel):
    items: list[IngestionRunOut]
    count: int


class RefreshViewsResponse(BaseModel):
    backend: str
    refreshed_views: list[str]
    rows: dict[str, int]
    duration_ms: float


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadyResponse(BaseModel):
    status: Literal["ready"]
    database: str
    latency_ms: float
    version: str


class ServiceInfo(BaseModel):
    name: str
    version: str
    environment: str
    docs: str
    api_prefix: str
