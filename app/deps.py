"""FastAPI dependencies: sessions, settings, JWT authentication and RBAC."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import User
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")


def get_db(request: Request) -> Iterator[Session]:
    session_factory = request.app.state.sessionmaker
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            401,
            "MISSING_TOKEN",
            "Authorization bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials, settings)
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AppError(401, "INVALID_TOKEN", "Access token subject is invalid") from exc

    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, "INVALID_TOKEN", "Token subject no longer exists")
    if not user.is_active:
        raise AppError(403, "INACTIVE_USER", "User account is disabled")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "ADMIN":
        raise AppError(403, "FORBIDDEN", "ADMIN role required for this operation")
    return user


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
