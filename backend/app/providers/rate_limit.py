"""Thread-safe token bucket rate limiter for external API calls."""

import threading
import time


class RateLimitExceededError(RuntimeError):
    """Raised when a caller cannot acquire a rate-limit token before timeout."""


class TokenBucketRateLimiter:
    """Enforces an average requests-per-second quota with bounded burst capacity."""

    def __init__(self, *, rate_per_second: float, burst: int = 5) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive")
        self._rate = rate_per_second
        self._capacity = float(max(burst, 1))
        self._tokens = self._capacity
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _refill_locked(self, now: float) -> None:
        elapsed = max(0.0, now - self._last_refill)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
        self._last_refill = now

    def try_acquire(self) -> bool:
        """Consume one token immediately if available, else return False."""
        with self._lock:
            self._refill_locked(time.monotonic())
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False

    def acquire(self, *, timeout_seconds: float | None = 30.0) -> None:
        """Block until a token is available or raise RateLimitExceededError on timeout."""
        deadline = None if timeout_seconds is None else time.monotonic() + timeout_seconds
        while True:
            with self._lock:
                self._refill_locked(time.monotonic())
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait_for = (1.0 - self._tokens) / self._rate
            if deadline is not None and time.monotonic() + wait_for > deadline:
                raise RateLimitExceededError("External provider rate-limit wait exceeded timeout")
            time.sleep(min(wait_for, 0.25))


_REGISTRY_LOCK = threading.Lock()
_LIMITERS: dict[str, TokenBucketRateLimiter] = {}


def get_provider_limiter(provider_name: str, rate_per_second: float) -> TokenBucketRateLimiter:
    """Return a shared process-wide TokenBucketRateLimiter for the named provider."""
    with _REGISTRY_LOCK:
        existing = _LIMITERS.get(provider_name)
        if existing is None:
            existing = TokenBucketRateLimiter(rate_per_second=rate_per_second)
            _LIMITERS[provider_name] = existing
        return existing
