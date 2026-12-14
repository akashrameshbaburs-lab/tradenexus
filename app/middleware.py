"""Request-id correlation, JSON access logs, and per-IP rate limiting."""

from __future__ import annotations

import logging
import math
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.errors import envelope
from app.logging_config import request_id_ctx
from app.rate_limit import TokenBucketLimiter

access_logger = logging.getLogger("tradenexus.request")

EXEMPT_PATHS = {"/healthz", "/healthz/ready", "/docs", "/redoc", "/openapi.json", "/favicon.ico"}


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "").strip()
        request_id = incoming[:64] if incoming and all(c.isalnum() or c in "-_." for c in incoming) else uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception:
            access_logger.exception("request_failed", extra={"extra_fields": {"method": request.method, "path": request.url.path}})
            response = JSONResponse(
                status_code=500,
                content=envelope(request, "INTERNAL_ERROR", "An unexpected error occurred"),
            )
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = f"{duration_ms:.2f}"
        access_logger.info(
            "request_completed",
            extra={
                "extra_fields": {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "query": request.url.query,
                    "status": status_code,
                    "duration_ms": duration_ms,
                    "client_ip": _client_ip(request),
                }
            },
        )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, limiter: TokenBucketLimiter, enabled: bool = True) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self.limiter = limiter
        self.enabled = enabled

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if not self.enabled or path in EXEMPT_PATHS or path.startswith("/docs"):
            return await call_next(request)

        ip = _client_ip(request)
        allowed, remaining = self.limiter.consume(ip)
        if not allowed:
            retry_after = max(1, math.ceil((1.0 - remaining) / self.limiter.refill_per_second))
            return JSONResponse(
                status_code=429,
                content=envelope(
                    request,
                    "RATE_LIMITED",
                    "Rate limit exceeded. Retry later.",
                    {"limit": int(self.limiter.capacity), "retry_after_seconds": retry_after},
                ),
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(int(self.limiter.capacity)),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(int(self.limiter.capacity))
        response.headers["X-RateLimit-Remaining"] = str(int(remaining))
        return response
