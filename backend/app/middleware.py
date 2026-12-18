"""API security middleware: Request-ID correlation, body size limit, and sliding-window rate limiter."""

from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

import jwt
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.app.config import get_settings
from backend.app.observability import metrics_registry, request_id_ctx

logger = logging.getLogger("saferoute.middleware")


class SlidingWindowRateLimiter:
    """In-memory per-(tier, client_key) sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._buckets.clear()

    def allow(self, key: str, max_requests: int, window_seconds: float) -> Tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        dq = self._buckets[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
            return False, retry_after
        dq.append(now)
        return True, 0


rate_limiter = SlidingWindowRateLimiter()


def _endpoint_quota(path: str, method: str) -> Tuple[str, int, float]:
    if path.startswith("/api/v1/auth/"):
        return "auth", 20, 60.0
    if path.startswith("/api/v1/reports") and method == "POST":
        return "report_write", 15, 60.0
    if path.startswith("/api/v1/maps/routes/analyze") or path.startswith("/api/v1/maps/routes/generate"):
        return "routing", 30, 60.0
    if path.startswith("/api/v1/maps/search") or path.startswith("/api/v1/maps/reverse"):
        return "geocoding", 45, 60.0
    if path.startswith("/api/v1/ml/"):
        return "ml_predict", 60, 60.0
    return "general", 180, 60.0


def _client_identity(request: Request) -> str:
    auth_hdr = request.headers.get("authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr.split(" ", 1)[1].strip()
        try:
            settings = get_settings()
            claims = jwt.decode(tok, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            if claims.get("sub"):
                return f"user:{claims['sub']}"
        except Exception:
            pass
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        ip = forwarded.split(",")[0].strip()
    else:
        ip = request.client.host if request.client else "unknown"
    return f"ip:{ip}"


_NO_STORE_PREFIXES = (
    "/api/v1/auth/",
    "/api/v1/admin/",
    "/api/v1/reports/my",
    "/api/v1/navigation/",
    "/api/v1/vehicles",
)


def _apply_security_headers(response: Response, path: str, req_id: str) -> None:
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=()"
    if any(path.startswith(prefix) for prefix in _NO_STORE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"


class SecurityAndObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        req_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()

        path = request.url.path
        try:
            # Enforce request size limit for write methods
            if request.method in {"POST", "PUT", "PATCH"}:
                content_len = request.headers.get("content-length")
                if content_len and content_len.isdigit() and int(content_len) > settings.MAX_REQUEST_BODY_BYTES:
                    resp = JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds maximum allowed size.", "request_id": req_id},
                    )
                    _apply_security_headers(resp, path, req_id)
                    return resp
                body = await request.body()
                if len(body) > settings.MAX_REQUEST_BODY_BYTES:
                    resp = JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds maximum allowed size.", "request_id": req_id},
                    )
                    _apply_security_headers(resp, path, req_id)
                    return resp

            # Enforce sliding-window rate limits (skip health/ready probes)
            if settings.RATE_LIMIT_ENABLED and path not in {"/health", "/ready"}:
                tier, max_req, win_s = _endpoint_quota(path, request.method)
                ident = _client_identity(request)
                allowed, retry_after = rate_limiter.allow(f"{tier}:{ident}", max_req, win_s)
                if not allowed:
                    resp = JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Please retry later.", "request_id": req_id},
                        headers={"Retry-After": str(retry_after)},
                    )
                    _apply_security_headers(resp, path, req_id)
                    return resp

            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            metrics_registry.record_request(f"{request.method} {path}", response.status_code, elapsed_ms)
            _apply_security_headers(response, path, req_id)
            logger.info("%s %s status=%s latency_ms=%.2f", request.method, path, response.status_code, elapsed_ms)
            return response
        finally:
            request_id_ctx.reset(token)
