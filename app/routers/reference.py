"""Country and commodity reference data."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_db
from app.models import Commodity, Country
from app.schemas import CommodityOut, CountryOut

router = APIRouter(tags=["reference"])


@router.get("/countries", response_model=list[CountryOut])
def list_countries(
    region: str | None = Query(default=None, min_length=2, max_length=64),
    db: Session = Depends(get_db),
) -> list[Country]:
    stmt = select(Country).order_by(Country.name)
    if region:
        stmt = stmt.where(Country.region.ilike(f"%{region}%"))
    return list(db.scalars(stmt).all())


@router.get("/commodities", response_model=list[CommodityOut])
def list_commodities(
    chapter: str | None = Query(default=None, pattern=r"^\d{1,2}$"),
    db: Session = Depends(get_db),
) -> list[Commodity]:
    stmt = select(Commodity).order_by(Commodity.hs_code)
    if chapter:
        stmt = stmt.where(Commodity.chapter == chapter.zfill(2))
    return list(db.scalars(stmt).all())
