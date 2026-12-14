"""Data provenance metadata."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_db
from app.models import IngestionRun
from app.schemas import IngestionRunsResponse

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/ingestion-runs", response_model=IngestionRunsResponse)
def ingestion_runs(
    limit: int = Query(default=50, ge=1, le=200),
    status: str | None = Query(default=None, pattern=r"^(RUNNING|SUCCESS|FAILED)$"),
    db: Session = Depends(get_db),
) -> IngestionRunsResponse:
    stmt = select(IngestionRun).order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
    if status:
        stmt = stmt.where(IngestionRun.status == status)
    rows = list(db.scalars(stmt.limit(limit)).all())
    return IngestionRunsResponse.model_validate({"items": rows, "count": len(rows)})
