"""Users: list/profile (yt_core), liked videos (yt_videos), history (Cassandra)."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Query

from .. import vitess
from ..cassandra_db import db as cassandra

router = APIRouter(tags=["users"])


def require_user(user_id: int) -> dict:
    """Cross-keyspace integrity check used by every write that stores a
    user_id outside yt_core (ratings, Cassandra rows): MySQL cannot enforce
    that foreign key, so the application does."""
    user = vitess.query_one("SELECT user_id, username FROM yt_core.users WHERE user_id = %s",
                            (user_id,))
    if user is None:
        raise HTTPException(404, f"user {user_id} does not exist")
    return user


@router.get("/users")
def list_users(q: str = "", limit: int = Query(30, ge=1, le=200)):
    if q:
        return vitess.query(
            "SELECT user_id, username, country FROM yt_core.users "
            "WHERE username LIKE %s ORDER BY username LIMIT %s", (q + "%", limit))
    return vitess.query("SELECT user_id, username, country FROM yt_core.users "
                        "ORDER BY user_id LIMIT %s", (limit,))


@router.get("/users/{user_id}")
def get_user(user_id: int):
    user = vitess.query_one(
        "SELECT user_id, username, email, country, join_date, birthday "
        "FROM yt_core.users WHERE user_id = %s", (user_id,))
    if user is None:
        raise HTTPException(404, "user not found")
    user["channels"] = vitess.query(
        "SELECT channel_id, channel_name, subscribe_cnt, video_cnt "
        "FROM yt_core.channels WHERE user_id = %s ORDER BY channel_id", (user_id,))
    # JOIN inside one keyspace (yt_core): uses the FKs + idx on subscriptions
    user["subscriptions"] = vitess.query(
        "SELECT c.channel_id, c.channel_name, c.subscribe_cnt, s.subscribed_at "
        "FROM yt_core.subscriptions s "
        "JOIN yt_core.channels c ON c.channel_id = s.channel_id "
        "WHERE s.user_id = %s ORDER BY s.subscribed_at DESC", (user_id,))
    return user


@router.get("/users/{user_id}/liked")
def liked_videos(user_id: int, limit: int = Query(20, ge=1, le=100)):
    """'Videos I liked'. ratings is sharded by video_id, so this query has no
    shard key: Vitess scatters it to every shard. On each shard MySQL uses
    idx_ratings_user (see the index benchmark in the Lab)."""
    t0 = time.perf_counter()
    rows = vitess.query(
        "SELECT r.video_id, r.rated_at, v.video_name, v.view_cnt, v.thumbnail "
        "FROM yt_videos.ratings r JOIN yt_videos.videos v ON v.video_id = r.video_id "
        "WHERE r.user_id = %s AND r.`type` = 'like' "
        "ORDER BY r.rated_at DESC LIMIT %s", (user_id, limit))
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000, 2), "videos": rows}


@router.get("/users/{user_id}/history")
def watch_history(user_id: int, limit: int = Query(30, ge=1, le=200)):
    """Cassandra: one partition read (user_id), already sorted newest first."""
    rows = cassandra.execute(
        "SELECT watched_at, video_id, video_name, channel_name "
        "FROM watch_history_by_user WHERE user_id = ? LIMIT ?", (user_id, limit))
    return [{**r, "watched_at": r["watched_at"].isoformat() + "Z"} for r in rows]
