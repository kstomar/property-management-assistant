from functools import lru_cache

import redis

from app.config import get_settings
from app.services.common import DomainError

WAKE_KEY = "worker:wake"
HEARTBEAT_KEY = "worker:heartbeat"


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=15,  # Longer than the worker's blocking read.
    )


def wake_worker() -> None:
    """Ask the worker to run now. Work is stored in PostgreSQL, so a lost signal only causes a short delay."""
    try:
        client = get_redis()
        client.lpush(WAKE_KEY, "1")
        client.ltrim(WAKE_KEY, 0, 0)
    except redis.RedisError:
        pass


def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    client = get_redis()
    with client.pipeline() as pipeline:
        pipeline.set(f"rate:{key}", 0, ex=window_seconds, nx=True)
        pipeline.incr(f"rate:{key}")
        count = pipeline.execute()[1]
    if count > limit:
        raise DomainError("Too many attempts. Wait a few minutes and try again.", 429)
