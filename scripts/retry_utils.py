"""Small retry helpers: respect Retry-After and add bounded jitter."""

from __future__ import annotations

import email.utils
import random
import time


RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}
MAX_DELAY_SECONDS = 30.0


def parse_retry_after(value, *, now: float | None = None) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    current = time.time() if now is None else now
    return max(0.0, when.timestamp() - current)


def backoff_seconds(
    attempt: int,
    retry_after: float | None = None,
    *,
    base: float = 0.5,
    cap: float = MAX_DELAY_SECONDS,
    rng: random.Random | None = None,
) -> float:
    """Return a bounded delay; Retry-After is a floor, never shortened by jitter."""
    exponent = max(0, int(attempt))
    delay = min(cap, base * (2 ** exponent))
    if retry_after is not None and retry_after > delay:
        delay = min(cap, retry_after)
    if delay <= 0:
        return 0.0
    generator = rng or random
    ceiling = min(cap, delay + min(1.0, delay * 0.1))
    return max(delay, generator.uniform(delay, ceiling)) if ceiling > delay else delay
