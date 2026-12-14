"""Trade flow browsing with filters, bounded pagination and a sort whitelist."""

from __future__ import annotations

import math
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import get_app_settings, get_db
from app.errors import AppError
from app.models import TradeFlow
from app.schemas import FlowOut, PaginatedFlows

router = APIRouter(tags=["flows"])

SORTABLE = {
    "id": TradeFlow.id,
    "year": TradeFlow.year,
    "month": TradeFlow.month,
    "reporter_iso": TradeFlow.reporter_iso,
    "partner_iso": TradeFlow.partner_iso,
    "flow": TradeFlow.flow,
    "hs_code": TradeFlow.hs_code,
    "value_usd": TradeFlow.value_usd,
    "quantity": TradeFlow.quantity,
}


def _apply_filters(
    stmt: Select,
    *,
    reporter: str | None,
    partner: str | None,
    flow: str | None,
    hs_code: str | None,
    start_year: int | None,
    end_year: int | None,
) -> Select:
    if reporter:
        stmt = stmt.where(TradeFlow.reporter_iso == reporter.upper())
    if partner:
        stmt = stmt.where(TradeFlow.partner_iso == partner.upper())
    if flow:
        stmt = stmt.where(TradeFlow.flow == flow)
    if hs_code:
        if len(hs_code) == 6:
            stmt = stmt.where(TradeFlow.hs_code == hs_code)
        else:
            stmt = stmt.where(TradeFlow.hs_code.like(f"{hs_code}%"))
    if start_year is not None:
        stmt = stmt.where(TradeFlow.year >= start_year)
    if end_year is not None:
        stmt = stmt.where(TradeFlow.year <= end_year)
    return stmt


@router.get("/flows", response_model=PaginatedFlows)
def list_flows(
    reporter: str | None = Query(default=None, pattern=r"^[A-Za-z]{3}$"),
    partner: str | None = Query(default=None, pattern=r"^[A-Za-z]{3}$"),
    flow: Literal["EXPORT", "IMPORT"] | None = Query(default=None),
    hs_code: str | None = Query(default=None, pattern=r"^\d{2,6}$"),
    start_year: int | None = Query(default=None, ge=1900, le=2100),
    end_year: int | None = Query(default=None, ge=1900, le=2100),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1),
    sort: str = Query(default="-year", max_length=32),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedFlows:
    if start_year is not None and end_year is not None and start_year > end_year:
        raise AppError(
            422,
            "INVALID_RANGE",
            "start_year must be less than or equal to end_year",
            {"start_year": start_year, "end_year": end_year},
        )
    size = page_size if page_size is not None else settings.page_size_default
    if size > settings.page_size_max:
        raise AppError(
            422,
            "PAGE_SIZE_EXCEEDED",
            f"page_size must be at most {settings.page_size_max}",
            {"page_size": size, "max": settings.page_size_max},
        )
    if size < 1:
        raise AppError(422, "INVALID_PAGE_SIZE", "page_size must be positive")

    descending = sort.startswith("-")
    field = sort[1:] if descending else sort
    if field not in SORTABLE:
        raise AppError(
            422,
            "INVALID_SORT",
            f"Unsupported sort field '{field}'",
            {"allowed": sorted(SORTABLE)},
        )
    column = SORTABLE[field]
    order = column.desc() if descending else column.asc()

    filtered = _apply_filters(
        select(TradeFlow),
        reporter=reporter,
        partner=partner,
        flow=flow,
        hs_code=hs_code,
        start_year=start_year,
        end_year=end_year,
    )
    total = int(
        db.scalar(
            _apply_filters(
                select(func.count()).select_from(TradeFlow),
                reporter=reporter,
                partner=partner,
                flow=flow,
                hs_code=hs_code,
                start_year=start_year,
                end_year=end_year,
            )
        )
        or 0
    )
    rows = db.scalars(
        filtered.order_by(order, TradeFlow.id.asc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    pages = math.ceil(total / size) if total else 0
    return PaginatedFlows(
        items=[FlowOut.model_validate(row) for row in rows],
        page=page,
        page_size=size,
        total=total,
        pages=pages,
        has_next=page < pages,
        sort=("-" if descending else "") + field,
    )
