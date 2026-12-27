"""HTTP middleware providing X-Request-ID logging and sliding-window rate limiting."""

import logging
import threading
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.logging_config import request_id_var

logger = logging.getLogger(__name__)
_EXEMPT_PATHS = frozenset({"/api/health", "/api/health/detailed"})


class SlidingWindowRateLimiter:
    """Thread-safe per-client-IP sliding-window HTTP rate limiter."""

    def __init__(self, *, max_requests: int, window_seconds: float = 60.0) -> None:
        self._max_requests = max(max_requests, 1)
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client_key: str) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)` for the given client key."""
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._hits[client_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, int(self._window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0


class RequestContextAndRateLimitMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, emit structured access logs, and throttle abusive clients."""

    def __init__(self, app: ASGIApp, *, max_requests_per_minute: int) -> None:
        super().__init__(app)
        self._limiter = SlidingWindowRateLimiter(
            max_requests=max_requests_per_minute,
            window_seconds=60.0,
        )

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_var.set(req_id)
        started = time.perf_counter()
        try:
            if request.url.path not in _EXEMPT_PATHS:
                client_ip = request.client.host if request.client else "unknown"
                allowed, retry_after = self._limiter.check(client_ip)
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Try again shortly."},
                        headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                    )
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "HTTP request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        finally:
            request_id_var.reset(token)
