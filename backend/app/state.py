"""Objects shared by all routers, created once at start-up (see main.py)."""
from __future__ import annotations

from typing import Optional

import redis

from .redis_layer import CounterFlusher, VideoRedis
from .repository import VitessRepository

redis_client: Optional[redis.Redis] = None
repo: Optional[VitessRepository] = None
video_redis: Optional[VideoRedis] = None
flusher: Optional[CounterFlusher] = None


def layer() -> VideoRedis:
    if video_redis is None:
        raise RuntimeError("Redis layer not initialised")
    return video_redis


def r() -> redis.Redis:
    if redis_client is None:
        raise RuntimeError("Redis not initialised")
    return redis_client
