"""Videos: trending (Redis cache), search, watch page, views, likes, upload."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import redis_layer, state, vitess
from ..cassandra_db import db as cassandra
from .users import require_user

router = APIRouter(tags=["videos"])

TRENDING_KEY = "cache:trending"
TRENDING_TTL = 30            # seconds


class ViewBody(BaseModel):
    user_id: int
    session_id: str = Field(min_length=1, max_length=64)


class LikeBody(BaseModel):
    user_id: int
    event_id: str | None = None      # client-generated, reused on retries


class VideoCreate(BaseModel):
    channel_id: int
    category_id: int
    video_name: str = Field(min_length=1, max_length=255)
    description: str = ""
    vid_length: int = Field(gt=0)
    tags: list[str] = []


class VideoUpdate(BaseModel):
    video_name: str = Field(min_length=1, max_length=255)
    description: str | None = None


# ----------------------------------------------------------------- reads ---
@router.get("/categories")
def categories():
    return vitess.query("SELECT category_id, category_name FROM yt_core.categories "
                        "ORDER BY category_name")


@router.get("/videos/trending")
def trending(limit: int = Query(24, ge=1, le=60), nocache: bool = False):
    """Cache-aside on a whole result list. Without cache this is a scatter
    query: every shard returns its top-N by view_cnt (idx_videos_views) and
    VTGate merges the sorted streams."""
    r = state.r()
    key = f"{TRENDING_KEY}:{limit}"
    t0 = time.perf_counter()
    if not nocache:
        cached = r.get(key)
        if cached is not None:
            return {"source": "cache", "elapsed_ms": _ms(t0), "videos": json.loads(cached)}
    rows = vitess.query(
        "SELECT video_id, video_name, thumbnail, view_cnt, like_cnt, upload_date, "
        "vid_length, channel_id FROM yt_videos.videos ORDER BY view_cnt DESC LIMIT %s",
        (limit,))
    _attach_channel_names(rows)
    payload = json.dumps(rows, default=str)
    r.set(key, payload, ex=TRENDING_TTL)
    return {"source": "db", "elapsed_ms": _ms(t0), "videos": json.loads(payload)}


@router.get("/videos/search")
def search(q: str = Query(min_length=2), category_id: int | None = None,
           limit: int = Query(24, ge=1, le=60)):
    """FULLTEXT search: no shard key in the WHERE -> scatter-gather."""
    sql = ("SELECT video_id, video_name, thumbnail, view_cnt, like_cnt, upload_date, "
           "vid_length, channel_id FROM yt_videos.videos "
           "WHERE MATCH(video_name, description) AGAINST (%s IN NATURAL LANGUAGE MODE)")
    params: list = [q]
    if category_id:
        sql += " AND category_id = %s"
        params.append(category_id)
    sql += " ORDER BY view_cnt DESC LIMIT %s"
    params.append(limit)
    t0 = time.perf_counter()
    rows = vitess.query(sql, params)
    _attach_channel_names(rows)
    return {"elapsed_ms": _ms(t0), "videos": rows}


@router.get("/videos/by-category/{category_id}")
def by_category(category_id: int, limit: int = Query(24, ge=1, le=60)):
    """Browse one category, newest first. No shard key -> scatter query, but
    each shard answers from idx_videos_category_date (no sort, no full scan)."""
    t0 = time.perf_counter()
    rows = vitess.query(
        "SELECT video_id, video_name, thumbnail, view_cnt, like_cnt, upload_date, "
        "vid_length, channel_id FROM yt_videos.videos WHERE category_id = %s "
        "ORDER BY upload_date DESC LIMIT %s", (category_id, limit))
    _attach_channel_names(rows)
    return {"elapsed_ms": _ms(t0), "videos": rows}


@router.get("/videos/{video_id}")
def open_video(video_id: int, user_id: int | None = None):
    """Watch page. Metadata through the Redis cache-aside (with stampede lock
    and negative caching), live views/likes from the Redis hash."""
    t0 = time.perf_counter()
    try:
        data = state.layer().open_video(video_id)
    except redis_layer.VideoNotFound:
        raise HTTPException(404, "video not found")
    data["elapsed_ms"] = _ms(t0)
    data["liked"] = False
    if user_id is not None:
        data["liked"] = vitess.query_one(
            "SELECT 1 AS x FROM yt_videos.ratings WHERE video_id = %s AND user_id = %s "
            "AND `type` = 'like'", (video_id, user_id)) is not None
    return data


# ---------------------------------------------------------------- writes ---
@router.post("/videos/{video_id}/view")
def count_view(video_id: int, body: ViewBody):
    """A qualified playback. Redis decides atomically (Lua) whether this
    session already counted; Cassandra appends the event to the history."""
    user = require_user(body.user_id)
    layer = state.layer()
    try:
        result = layer.count_view(video_id, body.session_id)
        meta, _ = layer._get_metadata(video_id)
    except redis_layer.VideoNotFound:
        raise HTTPException(404, "video not found")
    cassandra.execute(
        "INSERT INTO watch_history_by_user (user_id, watched_at, video_id, video_name, "
        "channel_name) VALUES (?, ?, ?, ?, ?)",
        (user["user_id"], datetime.now(timezone.utc), video_id,
         meta.get("video_name"), meta.get("channel_name")))
    return result


@router.post("/videos/{video_id}/like")
def like(video_id: int, body: LikeBody):
    require_user(body.user_id)
    try:
        return state.layer().apply_like(body.user_id, video_id,
                                        body.event_id or redis_layer.new_event_id(), True)
    except redis_layer.VideoNotFound:
        raise HTTPException(404, "video not found")


@router.delete("/videos/{video_id}/like/{user_id}")
def unlike(video_id: int, user_id: int, event_id: str | None = None):
    try:
        return state.layer().apply_like(user_id, video_id,
                                        event_id or redis_layer.new_event_id(), False)
    except redis_layer.VideoNotFound:
        raise HTTPException(404, "video not found")


@router.post("/videos", status_code=201)
def upload(body: VideoCreate):
    """Writes in TWO keyspaces. The video id comes from the Vitess sequence
    yt_core.video_seq. Inserting into videos also makes Vitess write the
    channel_video_lookup row (consistent_lookup vindex)."""
    channel = vitess.query_one("SELECT channel_id FROM yt_core.channels WHERE channel_id = %s",
                               (body.channel_id,))
    if channel is None:
        raise HTTPException(404, "channel not found")
    if vitess.query_one("SELECT 1 AS x FROM yt_core.categories WHERE category_id = %s",
                        (body.category_id,)) is None:
        raise HTTPException(404, "category not found")

    tag_ids = []
    for name in {t.strip().lower() for t in body.tags if t.strip()}:
        vitess.execute("INSERT IGNORE INTO yt_core.tags (tag_name) VALUES (%s)", (name[:100],))
        tag_ids.append(vitess.query_one("SELECT tag_id FROM yt_core.tags WHERE tag_name = %s",
                                        (name[:100],))["tag_id"])

    with vitess.conn() as c, c.cursor() as cur:
        cur.execute(
            "INSERT INTO yt_videos.videos (channel_id, category_id, video_name, description, "
            "vid_length, thumbnail) VALUES (%s, %s, %s, %s, %s, NULL)",
            (body.channel_id, body.category_id, body.video_name, body.description,
             body.vid_length))
        video_id = cur.lastrowid
        cur.execute("UPDATE yt_videos.videos SET thumbnail = %s WHERE video_id = %s",
                    (f"https://picsum.photos/seed/yt{video_id}/320/180", video_id))
        for tid in tag_ids:
            cur.execute("INSERT INTO yt_videos.video_tags (video_id, tag_id) VALUES (%s, %s)",
                        (video_id, tid))
        cur.execute("UPDATE yt_core.channels SET video_cnt = video_cnt + 1 "
                    "WHERE channel_id = %s", (body.channel_id,))
    state.r().delete(*state.r().keys(f"{TRENDING_KEY}:*") or ["_none_"])
    return {"video_id": video_id}


@router.patch("/videos/{video_id}")
def edit(video_id: int, body: VideoUpdate):
    """Update in MySQL, then invalidate the cached copy (cache-aside rule:
    the database is the truth, the cache is deleted, never patched)."""
    n = vitess.execute(
        "UPDATE yt_videos.videos SET video_name = %s, "
        "description = COALESCE(%s, description) WHERE video_id = %s",
        (body.video_name, body.description, video_id))
    if n == 0 and vitess.query_one("SELECT 1 AS x FROM yt_videos.videos WHERE video_id = %s",
                                   (video_id,)) is None:
        raise HTTPException(404, "video not found")
    state.layer().invalidate_video(video_id)
    return {"video_id": video_id, "cache": "invalidated"}


# --------------------------------------------------------------- helpers ---
def _attach_channel_names(rows: list[dict]) -> None:
    """Cross-keyspace 'join' done in the app with ONE IN (...) query."""
    ids = sorted({r["channel_id"] for r in rows})
    if not ids:
        return
    marks = ",".join(["%s"] * len(ids))
    names = {c["channel_id"]: c["channel_name"] for c in vitess.query(
        f"SELECT channel_id, channel_name FROM yt_core.channels WHERE channel_id IN ({marks})",
        ids)}
    for r in rows:
        r["channel_name"] = names.get(r["channel_id"])


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)
