"""Admin operations (RBAC-protected)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.deps import get_db, require_admin
from app.models import User
from app.routers.auth import record_audit
from app.schemas import RefreshViewsResponse
from app.views import refresh_views, view_backend

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/refresh-views", response_model=RefreshViewsResponse)
def refresh_materialized_views(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> RefreshViewsResponse:
    dialect = db.get_bind().dialect.name
    refreshed, rows, duration_ms = refresh_views(db, dialect)
    record_audit(
        db,
        request,
        action="ADMIN_REFRESH_VIEWS",
        actor=user,
        resource="views:" + ",".join(refreshed),
        detail=f"rows={rows}",
    )
    db.commit()
    return RefreshViewsResponse(
        backend=view_backend(dialect),
        refreshed_views=refreshed,
        rows=rows,
        duration_ms=duration_ms,
    )
