"""Fixed-window rate limiter backed by Redis. Simple by design — this
protects the login endpoint from brute-force password guessing, not a
general-purpose API gateway concern."""

from fastapi import HTTPException, status

from app.infrastructure.redis_client import redis_client


def check_rate_limit(key: str, max_attempts: int, window_seconds: int) -> None:
    redis_key = f"rate_limit:{key}"
    current = redis_client.incr(redis_key)
    if current == 1:
        redis_client.expire(redis_key, window_seconds)
    if current > max_attempts:
        ttl = redis_client.ttl(redis_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"محاولات كثيرة جداً. حاول مرة أخرى بعد {max(ttl, 1)} ثانية.",
        )
