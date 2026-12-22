from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from threading import Lock

from core.errors import GatewayError, RATE_LIMITED


@dataclass(slots=True)
class _Bucket:
    count: int = 0
    reset_at: float = 0.0
    started_at: float = 0.0
    window: int = 0


@dataclass(frozen=True, slots=True)
class QuotaCharge:
    """One counted request, tied to the window it was counted in."""

    key: str
    window: int


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, _Bucket] = {}
        self._lock = Lock()

    def check(self, key: str, *, limit: int, window_seconds: int, refundable: bool = True) -> QuotaCharge | None:
        """Count one request against `key`, or raise RATE_LIMITED when the window is full.

        `refundable` is only meaningful to RequestQuota, which shares this signature.
        """
        if limit == 0:
            return None
        with self._lock:
            now = monotonic()
            bucket = self._buckets.setdefault(key, _Bucket())
            if bucket.reset_at:
                bucket.reset_at = bucket.started_at + window_seconds
            if now >= bucket.reset_at:
                bucket.count = 0
                bucket.started_at = now
                bucket.reset_at = now + window_seconds
                bucket.window += 1
            if bucket.count >= limit:
                raise GatewayError(RATE_LIMITED, "rate limit exceeded", retryable=True)
            bucket.count += 1
            return QuotaCharge(key, bucket.window)

    def refund(self, charge: QuotaCharge) -> bool:
        """Give back one charge. Charges from a window that has since been reset are ignored."""
        with self._lock:
            bucket = self._buckets.get(charge.key)
            if bucket is None or bucket.window != charge.window or bucket.count <= 0:
                return False
            bucket.count -= 1
            return True


class RequestQuota:
    """The `ctx.limits` of one tool call: charges the shared limiter and can undo its own charges once.

    Services charge as the last step before contacting the upstream, after every check on the
    caller's input. A failure that follows a charge is therefore the upstream's or the gateway's.
    """

    def __init__(self, limiter: InMemoryRateLimiter) -> None:
        self._limiter = limiter
        self._charges: list[QuotaCharge] = []
        self._lock = Lock()

    def check(self, key: str, *, limit: int, window_seconds: int, refundable: bool = True) -> QuotaCharge | None:
        charge = self._limiter.check(key, limit=limit, window_seconds=window_seconds)
        if charge is not None and refundable:
            with self._lock:
                self._charges.append(charge)
        return charge

    def refund(self) -> None:
        with self._lock:
            charges, self._charges = self._charges, []
        for charge in charges:
            self._limiter.refund(charge)
