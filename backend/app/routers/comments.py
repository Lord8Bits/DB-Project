"""Comments, replies and comment likes in Cassandra.

Originally casandra_module/app/main.py (Ayman). Changes for the unified project:
  * listing no longer needs ?month=: comment_months_by_video gives the months
    that have comments (newest first) and we read them until `limit` is reached;
  * comment like totals use a native Cassandra COUNTER (comment_like_counts)
    instead of re-reading all 16 like shards on every like (old `recount`);
    the like row is written with IF NOT EXISTS (lightweight transaction) so
    liking twice never increments twice;
  * user_id / author_name come from yt_core.users (validated), not from the
    client; video_id is validated against yt_videos.videos;
  * CQL uses prepared statements (? placeholders).
"""
from __future__ import annotations

from datetime import datetime, timezone

from cassandra import DriverException
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .. import vitess
from ..cassandra_db import db
from ..cassandra_helpers import new_timeuuid, parse_uuid, stable_shard, uuid_to_month
from ..config import settings
from .users import require_user

router = APIRouter(tags=["comments (Cassandra)"])


class CommentCreate(BaseModel):
    user_id: int
    body: str = Field(min_length=1, max_length=10000)


class ReplyCreate(BaseModel):
    user_id: int
    body: str = Field(min_length=1, max_length=5000)
    reply_to_id: str | None = None


class LikeCreate(BaseModel):
    user_id: int


def now():
    return datetime.now(timezone.utc)


def _uuid_or_400(value: str):
    try:
        return parse_uuid(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _likes_of(cids) -> dict:
    out = {}
    for cid in cids:
        row = db.execute("SELECT likes FROM comment_like_counts WHERE comment_id = ?",
                         (cid,)).one()
        out[cid] = row["likes"] if row else 0
    return out


# --------------------------------------------------------------- comments ---
@router.post("/videos/{video_id}/comments", status_code=201)
def create_comment(video_id: int, data: CommentCreate):
    user = require_user(data.user_id)
    if vitess.query_one("SELECT 1 AS x FROM yt_videos.videos WHERE video_id = %s",
                        (video_id,)) is None:
        raise HTTPException(404, "video not found")
    cid, created = new_timeuuid(), now()
    month = created.strftime("%Y-%m")
    shard = stable_shard(cid, settings.comment_shards)
    db.execute("INSERT INTO comments_by_video (video_id, month, shard, comment_id, user_id, "
               "author_name, body, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (video_id, month, shard, cid, user["user_id"], user["username"], data.body,
                created))
    db.execute("INSERT INTO comment_months_by_video (video_id, month) VALUES (?, ?)",
               (video_id, month))
    db.execute("INSERT INTO comment_locations (comment_id, video_id, month, shard) "
               "VALUES (?, ?, ?, ?)", (cid, video_id, month, shard))
    return {"comment_id": str(cid), "video_id": video_id, "month": month, "shard": shard,
            "user_id": user["user_id"], "author_name": user["username"], "body": data.body,
            "created_at": created.isoformat(), "likes": 0}


@router.get("/videos/{video_id}/comments")
def list_comments(video_id: int, month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
                  limit: int = Query(20, ge=1, le=100)):
    if month:
        months = [month]
    else:
        months = [r["month"] for r in db.execute(
            "SELECT month FROM comment_months_by_video WHERE video_id = ?", (video_id,))]
    found: list[dict] = []
    for m in months:                      # newest month first
        for shard in range(settings.comment_shards):
            found.extend(db.execute(
                "SELECT comment_id, user_id, author_name, body, created_at "
                "FROM comments_by_video WHERE video_id = ? AND month = ? AND shard = ? "
                "LIMIT ?", (video_id, m, shard, limit)))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["comment_id"].time, reverse=True)
    found = found[:limit]
    likes = _likes_of([r["comment_id"] for r in found])
    return [{"comment_id": str(r["comment_id"]), "video_id": video_id,
             "user_id": r["user_id"], "author_name": r["author_name"], "body": r["body"],
             "created_at": r["created_at"].isoformat() + "Z" if r["created_at"] else None,
             "likes": likes[r["comment_id"]]}
            for r in found]


# ---------------------------------------------------------------- replies ---
@router.post("/comments/{comment_id}/replies", status_code=201)
def create_reply(comment_id: str, data: ReplyCreate):
    cid = _uuid_or_400(comment_id)
    reply_to = _uuid_or_400(data.reply_to_id) if data.reply_to_id else None
    user = require_user(data.user_id)
    if db.execute("SELECT comment_id FROM comment_locations WHERE comment_id = ?",
                  (cid,)).one() is None:
        raise HTTPException(404, "comment not found")
    month = uuid_to_month(cid)
    shard, rid, created = stable_shard(cid, settings.comment_shards), new_timeuuid(), now()
    db.execute("INSERT INTO replies_by_comment (comment_id, month, shard, reply_id, user_id, "
               "author_name, body, reply_to_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (cid, month, shard, rid, user["user_id"], user["username"], data.body,
                reply_to, created))
    db.execute("INSERT INTO reply_locations (reply_id, comment_id, month, shard) "
               "VALUES (?, ?, ?, ?)", (rid, cid, month, shard))
    return {"reply_id": str(rid), "comment_id": str(cid), "user_id": user["user_id"],
            "author_name": user["username"], "body": data.body,
            "reply_to_id": str(reply_to) if reply_to else None,
            "created_at": created.isoformat()}


@router.get("/comments/{comment_id}/replies")
def list_replies(comment_id: str, limit: int = Query(50, ge=1, le=200)):
    cid = _uuid_or_400(comment_id)
    try:
        month = uuid_to_month(cid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    shard = stable_shard(cid, settings.comment_shards)
    rows = db.execute("SELECT reply_id, user_id, author_name, body, reply_to_id, created_at "
                      "FROM replies_by_comment WHERE comment_id = ? AND month = ? "
                      "AND shard = ? LIMIT ?", (cid, month, shard, limit))
    return [{"reply_id": str(r["reply_id"]), "comment_id": str(cid), "user_id": r["user_id"],
             "author_name": r["author_name"], "body": r["body"],
             "reply_to_id": str(r["reply_to_id"]) if r["reply_to_id"] else None,
             "created_at": r["created_at"].isoformat() + "Z" if r["created_at"] else None}
            for r in rows]


# ---------------------------------------------------------------- deletes ---
@router.delete("/comments/{comment_id}", status_code=204, response_class=Response)
def delete_comment(comment_id: str) -> Response:
    cid = _uuid_or_400(comment_id)
    try:
        loc = db.execute("SELECT video_id, month, shard FROM comment_locations "
                         "WHERE comment_id = ?", (cid,)).one()
        if loc is None:
            raise HTTPException(404, "comment not found")
        for reply in db.execute("SELECT reply_id FROM replies_by_comment WHERE comment_id = ? "
                                "AND month = ? AND shard = ?",
                                (cid, loc["month"], loc["shard"])):
            db.execute("DELETE FROM reply_locations WHERE reply_id = ?", (reply["reply_id"],))
        db.execute("DELETE FROM replies_by_comment WHERE comment_id = ? AND month = ? "
                   "AND shard = ?", (cid, loc["month"], loc["shard"]))
        for shard in range(settings.like_shards):
            db.execute("DELETE FROM comment_likes WHERE comment_id = ? AND shard = ?",
                       (cid, shard))
        db.execute("DELETE FROM comment_like_counts WHERE comment_id = ?", (cid,))
        db.execute("DELETE FROM comments_by_video WHERE video_id = ? AND month = ? "
                   "AND shard = ? AND comment_id = ?",
                   (loc["video_id"], loc["month"], loc["shard"], cid))
        db.execute("DELETE FROM comment_locations WHERE comment_id = ?", (cid,))
    except DriverException as exc:
        raise HTTPException(503, "Cassandra operation failed") from exc
    return Response(status_code=204)


@router.delete("/replies/{reply_id}", status_code=204, response_class=Response)
def delete_reply(reply_id: str) -> Response:
    rid = _uuid_or_400(reply_id)
    try:
        loc = db.execute("SELECT comment_id, month, shard FROM reply_locations "
                         "WHERE reply_id = ?", (rid,)).one()
        if loc is None:
            raise HTTPException(404, "reply not found")
        db.execute("DELETE FROM replies_by_comment WHERE comment_id = ? AND month = ? "
                   "AND shard = ? AND reply_id = ?",
                   (loc["comment_id"], loc["month"], loc["shard"], rid))
        db.execute("DELETE FROM reply_locations WHERE reply_id = ?", (rid,))
    except DriverException as exc:
        raise HTTPException(503, "Cassandra operation failed") from exc
    return Response(status_code=204)


# ------------------------------------------------------------------ likes ---
@router.post("/comments/{comment_id}/likes")
def like_comment(comment_id: str, data: LikeCreate):
    cid = _uuid_or_400(comment_id)
    require_user(data.user_id)
    shard = stable_shard(str(data.user_id), settings.like_shards)
    # Lightweight transaction (Paxos): tells us if the row is NEW, so the
    # counter is incremented exactly once per (comment, user).
    applied = db.execute("INSERT INTO comment_likes (comment_id, shard, user_id, liked_at) "
                         "VALUES (?, ?, ?, ?) IF NOT EXISTS",
                         (cid, shard, data.user_id, now())).one()["[applied]"]
    if applied:
        db.execute("UPDATE comment_like_counts SET likes = likes + 1 WHERE comment_id = ?",
                   (cid,))
    return {"comment_id": str(cid), "user_id": data.user_id, "liked": True,
            "changed": applied, "likes": _likes_of([cid])[cid]}


@router.delete("/comments/{comment_id}/likes/{user_id}")
def unlike_comment(comment_id: str, user_id: int):
    cid = _uuid_or_400(comment_id)
    shard = stable_shard(str(user_id), settings.like_shards)
    applied = db.execute("DELETE FROM comment_likes WHERE comment_id = ? AND shard = ? "
                         "AND user_id = ? IF EXISTS", (cid, shard, user_id)).one()["[applied]"]
    if applied:
        db.execute("UPDATE comment_like_counts SET likes = likes - 1 WHERE comment_id = ?",
                   (cid,))
    return {"comment_id": str(cid), "user_id": user_id, "liked": False,
            "changed": applied, "likes": _likes_of([cid])[cid]}


@router.post("/comments/{comment_id}/likes/recount")
def recount(comment_id: str):
    """Maintenance only (the old algorithm): read all like shards and compare
    with the counter. Useful in the demo to prove the counter is right."""
    cid = _uuid_or_400(comment_id)
    real = 0
    for shard in range(settings.like_shards):
        real += sum(1 for _ in db.execute(
            "SELECT user_id FROM comment_likes WHERE comment_id = ? AND shard = ?",
            (cid, shard)))
    return {"comment_id": str(cid), "counter": _likes_of([cid])[cid], "recounted": real}
