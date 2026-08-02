from fastapi import Request, HTTPException, Depends
from app.core.redis import get_redis
from app.core.auth import AuthenticatedCandidate, get_current_candidate
from app.core.config import settings
import time
import structlog

logger = structlog.get_logger()


class RateLimitExceeded(HTTPException):
    def __init__(self, limit_type: str, retry_after: int):
        super().__init__(
            status_code=429,
            detail=f"Rate limit exceeded: {limit_type}. Retry after {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )


async def _sliding_window_check(
    redis,
    key: str,
    limit: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """
    Sliding window rate limit using Redis sorted set.
    Returns (allowed, retry_after_seconds).

    Algorithm:
    - Key is a sorted set: {member: timestamp, score: timestamp}
    - Remove all entries older than window
    - Count remaining entries
    - If count < limit: add current request, return allowed=True
    - If count >= limit: return allowed=False, retry_after = oldest_entry + window - now
    """
    now = time.time()
    window_start = now - window_seconds
    pipe = redis.pipeline()

    # Remove expired entries
    pipe.zremrangebyscore(key, 0, window_start)
    # Count current entries in window
    pipe.zcard(key)
    # Add current request
    pipe.zadd(key, {str(now): now})
    # Set key expiry to window duration
    pipe.expire(key, window_seconds)

    results = await pipe.execute()
    current_count = results[1]

    if current_count >= limit:
        # Get oldest entry to calculate retry_after
        oldest = await redis.zrange(key, 0, 0, withscores=True)
        retry_after = int(window_seconds)
        if oldest:
            oldest_ts = oldest[0][1]
            retry_after = max(1, int(oldest_ts + window_seconds - now))
        return False, retry_after

    return True, 0


# ── API rate limit: 100 requests per minute ───────────────────────────────

async def check_api_rate_limit(
    request: Request,
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
) -> AuthenticatedCandidate:
    """
    General API rate limit: 100 requests per minute per candidate.
    Applied to all API endpoints via router dependency.
    """
    redis = await get_redis()
    key = f"rl:api:{candidate.candidate_id}:{int(time.time() // 60)}"
    # Simple counter for per-minute limit (tumbling window is fine here)
    count = await redis.incr(key)
    await redis.expire(key, 60)

    if count > settings.rate_limit_api_rpm:
        logger.warning(
            "api_rate_limit_exceeded",
            candidate_id=str(candidate.candidate_id),
            count=count,
            limit=settings.rate_limit_api_rpm,
        )
        raise RateLimitExceeded("API requests", retry_after=60)

    return candidate


# ── Apply rate limit: 10 applications per hour ────────────────────────────

async def check_apply_rate_limit(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
) -> AuthenticatedCandidate:
    """
    Apply rate limit: 10 application submissions per hour per candidate.
    Prevents accidental bulk-queueing via WhatsApp command flood.
    Applied only to /apply/queue endpoint.
    """
    redis = await get_redis()
    key = f"rl:apply:{candidate.candidate_id}"

    allowed, retry_after = await _sliding_window_check(
        redis, key,
        limit=settings.rate_limit_apply_per_hour,
        window_seconds=3600,
    )

    if not allowed:
        logger.warning(
            "apply_rate_limit_exceeded",
            candidate_id=str(candidate.candidate_id),
            retry_after=retry_after,
        )
        raise RateLimitExceeded("Application submissions (10/hour)", retry_after=retry_after)

    return candidate


# ── Concurrent session limit: 5 active Playwright sessions ───────────────

async def check_concurrent_apply_limit(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
) -> AuthenticatedCandidate:
    """
    Concurrent session guard: maximum 5 active Playwright apply sessions
    per candidate at any time. Prevents memory exhaustion on apply workers.
    Set key is maintained by apply worker: added on start, removed on complete/fail.
    """
    redis = await get_redis()
    key = f"active_sessions:{candidate.candidate_id}"
    active = await redis.scard(key)

    if active >= settings.rate_limit_concurrent_sessions:
        logger.warning(
            "concurrent_session_limit_exceeded",
            candidate_id=str(candidate.candidate_id),
            active_sessions=active,
        )
        raise RateLimitExceeded(
            f"Concurrent applications ({settings.rate_limit_concurrent_sessions} max)",
            retry_after=300,
        )

    return candidate


# ── Plan quota check: monthly application limit ───────────────────────────

async def check_plan_quota(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
) -> AuthenticatedCandidate:
    """
    Checks whether candidate has remaining applications under their plan.
    Free: 10/month · Starter: 300/month · Pro: 900/month · Power: 3000/month
    Applied at /apply/queue — before queuing a task.
    """
    from app.core.database import AsyncSessionLocal
    from app.services.billing_service import get_subscription_usage

    async with AsyncSessionLocal() as db:
        usage = await get_subscription_usage(db, candidate.candidate_id)

    if usage.is_over_limit:
        raise HTTPException(
            status_code=402,
            detail=(
                f"Monthly application limit reached ({usage.used}/{usage.limit}). "
                f"Upgrade your plan at career.talentaiq.in/billing"
            ),
        )

    return candidate
