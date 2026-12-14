"""Authentication endpoints and audit helpers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import client_ip, get_app_settings, get_current_user, get_db
from app.errors import AppError
from app.models import AuditLog, User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def record_audit(
    db: Session,
    request: Request,
    *,
    action: str,
    actor: User | None = None,
    resource: str | None = None,
    detail: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            resource=resource,
            detail=detail,
            ip_address=client_ip(request),
            request_id=getattr(request.state, "request_id", None),
        )
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise AppError(409, "EMAIL_EXISTS", "An account with this email already exists")
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="ANALYST",
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit(db, request, action="USER_REGISTER", actor=user, resource=f"user:{user.id}")
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            401,
            "INVALID_CREDENTIALS",
            "Email or password is incorrect",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise AppError(403, "INACTIVE_USER", "User account is disabled")
    token, expires_in = create_access_token(user_id=user.id, role=user.role, settings=settings)
    record_audit(db, request, action="AUTH_LOGIN", actor=user, resource=f"user:{user.id}")
    db.commit()
    return TokenResponse(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
