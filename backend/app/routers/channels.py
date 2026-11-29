"""Channels: page, subscribe / unsubscribe (ACID transaction in yt_core)."""
from __future__ import annotations

import pymysql
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .. import vitess

router = APIRouter(tags=["channels"])


class SubscribeBody(BaseModel):
    user_id: int


@router.get("/channels")
def list_channels(limit: int = Query(30, ge=1, le=200)):
    return vitess.query(
        "SELECT channel_id, channel_name, subscribe_cnt, video_cnt, total_view_cnt "
        "FROM yt_core.channels ORDER BY subscribe_cnt DESC LIMIT %s", (limit,))


@router.get("/channels/{channel_id}")
def get_channel(channel_id: int, user_id: int | None = None):
    channel = vitess.query_one(
        "SELECT c.channel_id, c.channel_name, c.description, c.country, c.creation_date, "
        "c.subscribe_cnt, c.video_cnt, c.total_view_cnt, u.username AS owner "
        "FROM yt_core.channels c JOIN yt_core.users u ON u.user_id = c.user_id "
        "WHERE c.channel_id = %s", (channel_id,))
    if channel is None:
        raise HTTPException(404, "channel not found")
    # WHERE channel_id = ?  -> Vitess uses the consistent_lookup vindex
    # (channel_video_lookup) to visit only the shards holding this channel.
    channel["videos"] = vitess.query(
        "SELECT video_id, video_name, thumbnail, view_cnt, like_cnt, upload_date, vid_length "
        "FROM yt_videos.videos WHERE channel_id = %s "
        "ORDER BY upload_date DESC LIMIT 50", (channel_id,))
    channel["playlists"] = vitess.query(
        "SELECT playlist_id, title, video_cnt FROM yt_core.playlists "
        "WHERE channel_id = %s ORDER BY creation_date DESC", (channel_id,))
    channel["subscribed"] = False
    if user_id is not None:
        channel["subscribed"] = vitess.query_one(
            "SELECT 1 AS x FROM yt_core.subscriptions WHERE user_id = %s AND channel_id = %s",
            (user_id, channel_id)) is not None
    return channel


@router.post("/channels/{channel_id}/subscribe")
def subscribe(channel_id: int, body: SubscribeBody):
    """One ACID transaction in the unsharded keyspace:
        INSERT subscriptions + UPDATE channels.subscribe_cnt
    Either both happen or neither. The FOREIGN KEYs reject unknown users or
    channels (MySQL error 1452), which the API turns into HTTP 409."""
    try:
        with vitess.transaction() as cur:
            cur.execute("INSERT INTO yt_core.subscriptions (user_id, channel_id) "
                        "VALUES (%s, %s)", (body.user_id, channel_id))
            cur.execute("UPDATE yt_core.channels SET subscribe_cnt = subscribe_cnt + 1 "
                        "WHERE channel_id = %s", (channel_id,))
    except pymysql.err.IntegrityError as exc:
        code = exc.args[0]
        if code == 1062:
            raise HTTPException(409, "already subscribed") from exc
        if code == 1452:
            raise HTTPException(409, f"foreign key violation: {exc.args[1]}") from exc
        raise
    return _counts(channel_id, True)


@router.delete("/channels/{channel_id}/subscribe/{user_id}")
def unsubscribe(channel_id: int, user_id: int):
    with vitess.transaction() as cur:
        cur.execute("DELETE FROM yt_core.subscriptions WHERE user_id = %s AND channel_id = %s",
                    (user_id, channel_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "not subscribed")     # -> ROLLBACK
        cur.execute("UPDATE yt_core.channels SET subscribe_cnt = subscribe_cnt - 1 "
                    "WHERE channel_id = %s", (channel_id,))
    return _counts(channel_id, False)


def _counts(channel_id: int, subscribed: bool) -> dict:
    row = vitess.query_one("SELECT subscribe_cnt FROM yt_core.channels WHERE channel_id = %s",
                           (channel_id,))
    return {"channel_id": channel_id, "subscribed": subscribed,
            "subscribe_cnt": row["subscribe_cnt"] if row else 0}
