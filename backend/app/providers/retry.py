"""Shared retry, backoff, and error-logging wrapper for external API calls."""

import logging
from collections.abc import Callable

from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.providers.rate_limit import TokenBucketRateLimiter

logger = logging.getLogger(__name__)


def execute_with_retry[T](
    operation: Callable[[], T],
    *,
    operation_name: str,
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    retry_exceptions: tuple[type[Exception], ...] = (TimeoutError, ConnectionError, OSError),
    rate_limiter: TokenBucketRateLimiter | None = None,
) -> T:
    """Run an external I/O call with rate limiting, exponential backoff, and failure logging."""
    retrying = Retrying(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(multiplier=base_delay, max=max_delay),
        retry=retry_if_exception_type(retry_exceptions),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )

    # WHY: Acquire a token per attempt so retries never burst past external API quotas.
    def _guarded_operation() -> T:
        if rate_limiter is not None:
            rate_limiter.acquire()
        return operation()

    try:
        return retrying(_guarded_operation)
    except Exception:
        logger.exception(
            "External call failed after retries",
            extra={"operation": operation_name, "max_attempts": max_attempts},
        )
        raise
