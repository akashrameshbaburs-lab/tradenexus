"""Analytics endpoints. All computations are performed in SQL."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.deps import get_db
from app.schemas import (
    CachedRankingResponse,
    CommodityMixResponse,
    ConcentrationResponse,
    FlowType,
    GrowthResponse,
    OpportunitiesResponse,
    TopPartnersResponse,
    TradeBalanceResponse,
)
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])

ISO_PATTERN = r"^[A-Za-z]{3}$"
REPORTER_QUERY = Query(..., pattern=ISO_PATTERN, description="Reporter ISO3, e.g. IND")
YEAR_QUERY = Query(..., ge=1900, le=2100)
FLOW_QUERY = Query(default="EXPORT")
LIMIT_QUERY = Query(default=10, ge=1, le=50)


@router.get("/top-partners", response_model=TopPartnersResponse)
def top_partners(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    flow: FlowType = FLOW_QUERY,
    limit: int = LIMIT_QUERY,
    db: Session = Depends(get_db),
) -> TopPartnersResponse:
    return analytics.top_partners(db, reporter=reporter, year=year, flow=flow, limit=limit)


@router.get("/trade-balance", response_model=TradeBalanceResponse)
def trade_balance(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    db: Session = Depends(get_db),
) -> TradeBalanceResponse:
    return analytics.trade_balance(db, reporter=reporter, year=year)


@router.get("/growth", response_model=GrowthResponse)
def growth(
    reporter: str = REPORTER_QUERY,
    partner: str | None = Query(default=None, pattern=ISO_PATTERN),
    flow: FlowType = Query(default="IMPORT"),
    db: Session = Depends(get_db),
) -> GrowthResponse:
    return analytics.growth(db, reporter=reporter, partner=partner, flow=flow)


@router.get("/concentration", response_model=ConcentrationResponse)
def concentration(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    flow: FlowType = Query(default="EXPORT"),
    db: Session = Depends(get_db),
) -> ConcentrationResponse:
    return analytics.concentration(db, reporter=reporter, year=year, flow=flow)


@router.get("/commodity-mix", response_model=CommodityMixResponse)
def commodity_mix(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    flow: FlowType = Query(default="EXPORT"),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> CommodityMixResponse:
    return analytics.commodity_mix(db, reporter=reporter, year=year, flow=flow, limit=limit)


@router.get("/opportunities", response_model=OpportunitiesResponse)
def opportunities(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    flow: FlowType = Query(default="EXPORT"),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> OpportunitiesResponse:
    return analytics.opportunities(db, reporter=reporter, year=year, flow=flow, limit=limit)


@router.get("/cached-partner-ranking", response_model=CachedRankingResponse)
def cached_partner_ranking(
    reporter: str = REPORTER_QUERY,
    year: int = YEAR_QUERY,
    flow: FlowType = Query(default="EXPORT"),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> CachedRankingResponse:
    """Ranking served from the materialized view refreshed by /admin/refresh-views."""
    return analytics.cached_partner_ranking(
        db, reporter=reporter, year=year, flow=flow, limit=limit
    )
