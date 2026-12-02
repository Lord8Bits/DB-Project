"""
repository.py : the ONLY place where the Redis layer talks to the SQL side.

Originally redis_module/repository.py (Brahim). Changes for the unified
project:
  * MySQLRepository -> VitessRepository: targets the Vitess keyspaces
    (yt_videos.videos, yt_videos.ratings, yt_core.channels) through VTGate and
    reuses the shared connection pool of app/vitess.py;
  * videos now has a like_cnt column, so likes are persisted by the flush;
  * the flush also keeps channels.total_view_cnt (denormalized) up to date;
  * get_video() returns the channel name + category too (2 keyspaces), which
    is exactly the multi-query read the cache saves.

InMemoryRepository is unchanged: unit tests run without any database.
"""
from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from typing import Optional


class VideoRepository(ABC):
    """What the Redis layer needs from the relational database."""

    @abstractmethod
    def get_video(self, video_id: int) -> Optional[dict]:
        """Video metadata as a dict, or None if the video does not exist."""

    @abstractmethod
    def get_counters(self, video_id: int) -> Optional[tuple[int, int]]:
        """(view_cnt, number of likes), or None if no such video."""

    @abstractmethod
    def set_rating(self, user_id: int, video_id: int, liked: bool) -> bool:
        """Durably add (liked=True) or remove (liked=False) the user's like.
        Returns True only if the like really changed (no double counting)."""

    @abstractmethod
    def count_likes(self, video_id: int) -> int:
        """Real number of likes (source of truth, used to reconcile Redis)."""

    @abstractmethod
    def bulk_update_counters(self, rows: list[tuple[int, int, int]]) -> None:
        """Write (video_id, views, likes) rows into the videos table."""


# ---------------------------------------------------------------------------
# In-memory implementation: tests + demo (no database needed)
# ---------------------------------------------------------------------------
class InMemoryRepository(VideoRepository):
    def __init__(self, latency: float = 0.0):
        self.latency = latency
        self.videos: dict[int, dict] = {}
        self.counters: dict[int, tuple[int, int]] = {}
        self.ratings: set[tuple[int, int]] = set()
        self.db_reads = 0
        self.flush_calls = 0
        self.fail_updates = False
        self._lock = threading.Lock()

    def add_video(self, video_id: int, name: str, channel_id: int,
                  views: int = 0, likes: int = 0) -> None:
        with self._lock:
            self.videos[video_id] = {"video_id": video_id, "video_name": name,
                                     "channel_id": channel_id}
            self.counters[video_id] = (views, likes)
            for i in range(likes):
                self.ratings.add((-(i + 1), video_id))

    def _sleep(self) -> None:
        if self.latency:
            time.sleep(self.latency)

    def get_video(self, video_id):
        self._sleep()
        with self._lock:
            self.db_reads += 1
            video = self.videos.get(video_id)
            return dict(video) if video else None

    def get_counters(self, video_id):
        self._sleep()
        with self._lock:
            return self.counters.get(video_id)

    def set_rating(self, user_id, video_id, liked):
        with self._lock:
            key = (user_id, video_id)
            if liked and key not in self.ratings:
                self.ratings.add(key)
                return True
            if not liked and key in self.ratings:
                self.ratings.remove(key)
                return True
            return False

    def count_likes(self, video_id):
        with self._lock:
            return sum(1 for (_, v) in self.ratings if v == video_id)

    def bulk_update_counters(self, rows):
        if self.fail_updates:
            raise ConnectionError("MySQL is down (simulated)")
        with self._lock:
            self.flush_calls += 1
            for video_id, views, likes in rows:
                self.counters[video_id] = (views, likes)


# ---------------------------------------------------------------------------
# Real implementation: Vitess (VTGate)
# ---------------------------------------------------------------------------
class VitessRepository(VideoRepository):
    def __init__(self):
        from . import vitess        # imported lazily: tests do not need pymysql
        self.v = vitess
        self.db_reads = 0           # shown in the cache benchmark
        self.counter_writes = {}    # video_id -> UPDATEs written by the flusher (viral demo)

    def get_video(self, video_id):
        self.db_reads += 1
        # 1st query: routed to ONE shard of yt_videos (vindex on video_id).
        # The join with the reference table `categories` stays on that shard.
        video = self.v.query_one(
            "SELECT v.video_id, v.video_name, v.description, v.vid_length, "
            "v.thumbnail, v.upload_date, v.channel_id, v.category_id, "
            "c.category_name "
            "FROM yt_videos.videos v "
            "JOIN yt_videos.categories c ON c.category_id = v.category_id "
            "WHERE v.video_id = %s", (video_id,))
        if video is None:
            return None
        # 2nd query: yt_core (other keyspace) for the channel.
        channel = self.v.query_one(
            "SELECT channel_name, subscribe_cnt FROM yt_core.channels "
            "WHERE channel_id = %s", (video["channel_id"],))
        video["channel_name"] = channel["channel_name"] if channel else None
        # 3rd query: tags (same shard as the video) + names from yt_core.
        tags = self.v.query(
            "SELECT t.tag_name FROM yt_videos.video_tags vt "
            "JOIN yt_core.tags t ON t.tag_id = vt.tag_id "
            "WHERE vt.video_id = %s ORDER BY t.tag_name", (video_id,))
        video["tags"] = [t["tag_name"] for t in tags]
        return video

    def get_counters(self, video_id):
        row = self.v.query_one(
            "SELECT view_cnt FROM yt_videos.videos WHERE video_id = %s",
            (video_id,))
        if row is None:
            return None
        # Likes are warmed from the source of truth (ratings), not from the
        # persisted copy like_cnt, which may lag by one flush interval.
        return int(row["view_cnt"]), self.count_likes(video_id)

    def set_rating(self, user_id, video_id, liked):
        with self.v.conn() as c, c.cursor() as cur:
            if liked:
                # rowcount: 1 = inserted, 2 = dislike turned into like,
                # 0 = it already was a like (nothing changed).
                cur.execute(
                    "INSERT INTO yt_videos.ratings (video_id, user_id, `type`, rated_at) "
                    "VALUES (%s, %s, 'like', NOW()) "
                    "ON DUPLICATE KEY UPDATE "
                    "rated_at = IF(`type` = 'like', rated_at, NOW()), "
                    "`type` = 'like'", (video_id, user_id))
            else:
                cur.execute(
                    "DELETE FROM yt_videos.ratings "
                    "WHERE video_id = %s AND user_id = %s AND `type` = 'like'",
                    (video_id, user_id))
            return cur.rowcount > 0

    def count_likes(self, video_id):
        row = self.v.query_one(
            "SELECT COUNT(*) AS n FROM yt_videos.ratings "
            "WHERE video_id = %s AND `type` = 'like'", (video_id,))
        return int(row["n"])

    def bulk_update_counters(self, rows):
        if not rows:
            return
        with self.v.conn() as c, c.cursor() as cur:
            for video_id, views, likes in rows:
                cur.execute("SELECT channel_id, view_cnt FROM yt_videos.videos "
                            "WHERE video_id = %s", (video_id,))
                old = cur.fetchone()
                if old is None:
                    continue
                cur.execute("UPDATE yt_videos.videos SET view_cnt = %s, like_cnt = %s "
                            "WHERE video_id = %s", (views, likes, video_id))
                self.counter_writes[video_id] = self.counter_writes.get(video_id, 0) + 1
                delta = int(views) - int(old["view_cnt"])
                if delta > 0:   # counters only grow; avoid UNSIGNED underflow
                    # keep the denormalized channel total in sync
                    cur.execute("UPDATE yt_core.channels "
                                "SET total_view_cnt = total_view_cnt + %s "
                                "WHERE channel_id = %s", (delta, old["channel_id"]))
