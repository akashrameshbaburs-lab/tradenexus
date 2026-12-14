"""Liveness and readiness probes."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.config import Settings
from app.deps import get_app_settings, get_db
from app.errors import AppError
from app.schemas import HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthResponse)
def healthz(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.environment,
    )


@router.get("/healthz/ready", response_model=ReadyResponse)
def healthz_ready(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ReadyResponse:
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise AppError(503, "DATABASE_UNAVAILABLE", "Database readiness check failed") from exc
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return ReadyResponse(
        status="ready",
        database=request.app.state.engine.dialect.name,
        latency_ms=latency_ms,
        version=__version__,
    )
