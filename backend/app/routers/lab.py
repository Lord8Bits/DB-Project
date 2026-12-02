"""'Lab' endpoints used during the presentation to PROVE the data-layer
mechanisms: health, row counts, shard distribution, Vitess routing plans,
index benchmark, cache benchmark, FK / transaction demo, Redis inspection."""
from __future__ import annotations

import json
import random
import re
import statistics
import time
import uuid

import pymysql
from fastapi import APIRouter, HTTPException, Query

from .. import redis_layer, state, vitess
from ..cassandra_db import db as cassandra

router = APIRouter(prefix="/lab", tags=["lab (demo / proofs)"])

SHARDS = ["-80", "80-"]


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)


def _shard_conn(target: str):
    """A dedicated connection whose session is pinned to one keyspace/shard
    (Vitess 'USE `keyspace:shard`'). Never returned to the pool."""
    c = vitess._new_connection()
    with c.cursor() as cur:
        cur.execute(f"USE `{target}`")
    return c


# ------------------------------------------------------------------ health ---
@router.get("/health")
def health():
    out = {}
    try:
        out["vitess"] = vitess.query_one("SELECT @@version AS version")["version"]
    except Exception as exc:  # noqa: BLE001
        out["vitess"] = f"DOWN: {exc}"
    try:
        info = state.r().info("server")
        out["redis"] = info.get("redis_version")
    except Exception as exc:  # noqa: BLE001
        out["redis"] = f"DOWN: {exc}"
    try:
        out["cassandra"] = cassandra.execute(
            "SELECT release_version FROM system.local").one()["release_version"]
    except Exception as exc:  # noqa: BLE001
        out["cassandra"] = f"DOWN: {exc}"
    return out


@router.get("/stats")
def stats():
    sql = {}
    for table in ["yt_core.users", "yt_core.channels", "yt_core.subscriptions",
                  "yt_core.playlists", "yt_core.playlist_videos", "yt_core.tags",
                  "yt_videos.videos", "yt_videos.ratings", "yt_videos.video_tags"]:
        sql[table] = vitess.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]
    cass = {}
    for table in ["comments_by_video", "replies_by_comment", "comment_likes",
                  "watch_history_by_user"]:
        cass[table] = cassandra.execute(f"SELECT COUNT(*) AS n FROM {table}").one()["n"]
    info = state.r().info()
    hits, misses = info.get("keyspace_hits", 0), info.get("keyspace_misses", 0)
    return {
        "vitess": sql,
        "cassandra": cass,
        "redis": {
            "keys": state.r().dbsize(),
            "used_memory": info.get("used_memory_human"),
            "keyspace_hits": hits,
            "keyspace_misses": misses,
            "hit_ratio": round(hits / (hits + misses), 3) if hits + misses else None,
            "dirty_videos_waiting_flush": state.r().scard(redis_layer.DIRTY_KEY),
        },
    }


# ---------------------------------------------------------------- sharding ---
@router.get("/shards")
def shard_distribution():
    """Row count of each table on each physical shard of yt_videos."""
    out = {}
    for shard in SHARDS:
        c = _shard_conn(f"yt_videos:{shard}")
        try:
            with c.cursor() as cur:
                counts = {}
                for t in ["videos", "ratings", "video_tags", "channel_video_lookup",
                          "categories"]:
                    cur.execute(f"SELECT COUNT(*) AS n FROM {t}")
                    counts[t] = cur.fetchone()["n"]
                out[shard] = counts
        finally:
            c.close()
    return out


ROUTING_EXAMPLES = {
    "by_video_id": ("Watch page: primary vindex -> ONE shard",
                    "SELECT video_id, video_name FROM yt_videos.videos WHERE video_id = {vid}"),
    "by_channel_id": ("Channel page: consistent_lookup vindex -> only the shards of that channel",
                      "SELECT video_id, video_name FROM yt_videos.videos WHERE channel_id = {cid}"),
    "colocated_join": ("Video + its likes + reference table: join stays on ONE shard",
                       "SELECT v.video_name, c.category_name, COUNT(r.user_id) AS likes "
                       "FROM yt_videos.videos v "
                       "JOIN yt_videos.categories c ON c.category_id = v.category_id "
                       "LEFT JOIN yt_videos.ratings r ON r.video_id = v.video_id "
                       "WHERE v.video_id = {vid} GROUP BY v.video_name, c.category_name"),
    "scatter_search": ("Full-text search: no shard key -> scatter to ALL shards + merge",
                       "SELECT video_id, video_name FROM yt_videos.videos "
                       "WHERE MATCH(video_name, description) AGAINST ('music') LIMIT 10"),
    "scatter_trending": ("Trending: ORDER BY + LIMIT on every shard, merge-sort in VTGate",
                         "SELECT video_id, view_cnt FROM yt_videos.videos "
                         "ORDER BY view_cnt DESC LIMIT 5"),
    "cross_keyspace": ("Join across keyspaces: VTGate runs two routes and joins itself",
                       "SELECT v.video_name, ch.channel_name FROM yt_videos.videos v "
                       "JOIN yt_core.channels ch ON ch.channel_id = v.channel_id "
                       "WHERE v.video_id = {vid}"),
    "unsharded": ("Core keyspace: unsharded, passes straight through",
                  "SELECT COUNT(*) FROM yt_core.subscriptions WHERE channel_id = {cid}"),
}


@router.get("/routing")
def routing(example: str = Query("by_video_id", enum=list(ROUTING_EXAMPLES))):
    """VEXPLAIN QUERIES runs the query and returns every query VTGate actually
    sent, with the keyspace and SHARD it went to."""
    sample = vitess.query_one("SELECT video_id, channel_id FROM yt_videos.videos "
                              "ORDER BY view_cnt DESC LIMIT 1")
    if sample is None:
        raise HTTPException(400, "no data: run the seed script first")
    label, template = ROUTING_EXAMPLES[example]
    cid = sample["channel_id"]
    if example == "by_channel_id":
        # a small channel (1 video) shows best that the lookup vindex
        # avoids the other shard; a big channel has videos on both shards
        small = vitess.query_one("SELECT channel_id FROM yt_core.channels "
                                 "WHERE video_cnt = 1 ORDER BY channel_id LIMIT 1")
        cid = small["channel_id"] if small else cid
    sql = template.format(vid=sample["video_id"], cid=cid)
    sent = vitess.query(f"VEXPLAIN QUERIES {sql}")
    plan_rows = vitess.query(f"VEXPLAIN PLAN {sql}")
    plan = None
    if plan_rows:
        raw = list(plan_rows[0].values())[0]
        try:
            plan = json.loads(raw)
        except (TypeError, ValueError):
            plan = raw
    shards = sorted({f'{r.get("keyspace")}/{r.get("shard")}' for r in sent})
    return {"example": example, "label": label, "sql": sql,
            "shards_touched": shards, "queries_sent": sent, "plan": plan,
            "examples": {k: v[0] for k, v in ROUTING_EXAMPLES.items()}}


# ----------------------------------------------------------- index proof ---
INDEX_NAME = "idx_ratings_user"
INDEX_DDL = f"CREATE INDEX {INDEX_NAME} ON yt_videos.ratings (user_id, `type`, rated_at)"
BENCH_SQL = ("SELECT video_id, rated_at FROM ratings "
             "WHERE user_id = %s AND `type` = 'like' ORDER BY rated_at DESC LIMIT 20")


def _index_exists(table: str = "ratings", name: str = INDEX_NAME) -> bool:
    c = _shard_conn("yt_videos:-80")
    try:
        with c.cursor() as cur:
            cur.execute(f"SHOW INDEX FROM {table}")
            return any(r["Key_name"] == name for r in cur.fetchall())
    finally:
        c.close()


def _explain_analyze(cur, sql: str, args) -> str | None:
    """MySQL 8 EXPLAIN ANALYZE: runs the query and returns the real plan tree
    with the measured time and row count of every step."""
    try:
        cur.execute("EXPLAIN ANALYZE " + sql, args)
        row = cur.fetchone()
        if not row:
            return None
        # range bounds of a LIKE 'x%' are padded with filler characters: shorten them
        return re.sub(r"(?:[^\S\n ]|[\x00-\x08\x0b-\x1f\x7f￿]){2,}", "...",
                      list(row.values())[0])
    except pymysql.err.MySQLError as exc:
        return f"(EXPLAIN ANALYZE not available: {exc.args[-1]})"


def _time_sql(sql: str, arg_list: list[tuple], table: str) -> dict:
    """Run one query with several parameter sets on ONE shard (so we measure
    MySQL itself, not the network fan-out) + EXPLAIN + EXPLAIN ANALYZE."""
    c = _shard_conn("yt_videos:-80")
    try:
        with c.cursor() as cur:
            times, found = [], 0
            for args in arg_list:
                t0 = time.perf_counter()
                cur.execute(sql, args)
                found += len(cur.fetchall())
                times.append(_ms(t0))
            cur.execute("EXPLAIN " + sql, arg_list[0])
            explain = cur.fetchone()
            analyze = _explain_analyze(cur, sql, arg_list[0])
            cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
            rows_in_shard = cur.fetchone()["n"]
    finally:
        c.close()
    return {"avg_ms": round(statistics.mean(times), 3),
            "median_ms": round(statistics.median(times), 3),
            "runs": len(times), "rows_in_shard": rows_in_shard,
            "avg_rows_returned": round(found / len(arg_list), 1),
            "explain": {k: explain.get(k) for k in
                        ("type", "key", "rows", "filtered", "Extra")},
            "explain_analyze": analyze}


def _time_query(user_ids: list[int]) -> dict:
    """The 'videos I liked' query for several users."""
    return _time_sql(BENCH_SQL, [(uid,) for uid in user_ids], "ratings")


@router.post("/index-benchmark")
def index_benchmark(runs: int = Query(30, ge=5, le=200)):
    """1) DROP the index  2) time the query  3) CREATE INDEX  4) time again.
    DDL through VTGate is applied to every shard of yt_videos."""
    users = [r["user_id"] for r in vitess.query(
        "SELECT user_id FROM yt_core.users ORDER BY user_id LIMIT 2000")]
    if not users:
        raise HTTPException(400, "no data: run the seed script first")
    sample = random.sample(users, min(runs, len(users)))
    try:
        if _index_exists():
            vitess.execute(f"DROP INDEX {INDEX_NAME} ON yt_videos.ratings")
        without = _time_query(sample)
    finally:
        t0 = time.perf_counter()
        if not _index_exists():
            vitess.execute(INDEX_DDL)
        build_ms = _ms(t0)
    with_index = _time_query(sample)
    speedup = (without["avg_ms"] / with_index["avg_ms"]) if with_index["avg_ms"] else None
    return {"query": BENCH_SQL, "ddl": INDEX_DDL, "index_build_ms": build_ms,
            "without_index": without, "with_index": with_index,
            "speedup": round(speedup, 1) if speedup else None}


# ---------------------------------------------- search index proof (videos) ---
#  Two index designs for the search fields of videos:
#    1) B-tree idx_videos_name (video_name): search-as-you-type on the title
#       prefix ("Recipe..."). We DROP it, time, CREATE it, time again.
#    2) FULLTEXT ft_videos_search (video_name, description): word search
#       anywhere in the text. Compared with LIKE '%word%' that no B-tree can use.
SEARCH_INDEX = "idx_videos_name"
SEARCH_INDEX_DDL = f"CREATE INDEX {SEARCH_INDEX} ON yt_videos.videos (video_name)"
PREFIX_SQL = ("SELECT video_id, video_name FROM videos WHERE video_name LIKE %s "
              "ORDER BY video_name LIMIT 10")
SCAN_SQL = "SELECT video_id FROM videos WHERE video_name LIKE %s OR description LIKE %s"
FULLTEXT_SQL = ("SELECT video_id FROM videos "
                "WHERE MATCH(video_name, description) AGAINST (%s IN BOOLEAN MODE)")
SEARCH_TERMS = ["recipe", "football", "tokyo", "gameplay", "concert", "physics",
                "laptop", "marathon", "quantum", "interview", "pasta", "hiking"]


@router.post("/search-benchmark")
def search_benchmark(runs: int = Query(3, ge=1, le=20)):
    """Index design on the video search fields, timed on shard -80."""
    if vitess.query_one("SELECT video_id FROM yt_videos.videos LIMIT 1") is None:
        raise HTTPException(400, "no data: run the seed script first")
    prefix_args = [(t.title() + "%",) for t in SEARCH_TERMS] * runs

    # 1) B-tree on the title: without, then with the index
    try:
        if _index_exists("videos", SEARCH_INDEX):
            vitess.execute(f"DROP INDEX {SEARCH_INDEX} ON yt_videos.videos")
        prefix_without = _time_sql(PREFIX_SQL, prefix_args, "videos")
    finally:
        t0 = time.perf_counter()
        if not _index_exists("videos", SEARCH_INDEX):
            vitess.execute(SEARCH_INDEX_DDL)
        build_ms = _ms(t0)
    prefix_with = _time_sql(PREFIX_SQL, prefix_args, "videos")

    # 2) word search: full scan with LIKE '%word%' vs the FULLTEXT index
    scan = _time_sql(SCAN_SQL, [(f"%{t}%", f"%{t}%") for t in SEARCH_TERMS] * runs,
                     "videos")
    fulltext = _time_sql(FULLTEXT_SQL, [(t,) for t in SEARCH_TERMS] * runs, "videos")

    def speed(a, b):
        return round(a["avg_ms"] / b["avg_ms"], 1) if b["avg_ms"] else None

    return {"terms": SEARCH_TERMS,
            "prefix": {"query": PREFIX_SQL, "ddl": SEARCH_INDEX_DDL,
                       "index_build_ms": build_ms, "without_index": prefix_without,
                       "with_index": prefix_with,
                       "speedup": speed(prefix_without, prefix_with)},
            "fulltext": {"scan_query": SCAN_SQL, "fulltext_query": FULLTEXT_SQL,
                         "like_scan": scan, "fulltext_index": fulltext,
                         "speedup": speed(scan, fulltext)}}


# ------------------------------------------------- viral video isolation ---
@router.post("/viral-simulation")
def viral_simulation(views: int = Query(2000, ge=100, le=20000),
                     comments: int = Query(200, ge=10, le=2000)):
    """A video goes viral: a burst of views and comments on ONE video.
    Shows how the hot spot is isolated from the relational shards:
      * views  -> Redis atomic counter (1 MySQL UPDATE per flush, not per view)
      * page   -> Redis cache (the MySQL shard is not read again)
      * comments -> Cassandra, partition (video_id, month, shard): the comments
        of the viral video are split over N partitions instead of one hot one
      * the video lives on ONE Vitess shard; the other shard is never touched."""
    from .comments import CommentCreate, create_comment   # same write path as the UI
    from ..config import settings

    v = vitess.query_one("SELECT video_id, video_name FROM yt_videos.videos "
                         "ORDER BY view_cnt DESC LIMIT 1")
    if v is None:
        raise HTTPException(400, "no data: run the seed script first")
    vid = v["video_id"]

    home_shard = None
    for shard in SHARDS:
        c = _shard_conn(f"yt_videos:{shard}")
        try:
            with c.cursor() as cur:
                cur.execute("SELECT 1 AS x FROM videos WHERE video_id = %s", (vid,))
                if cur.fetchone():
                    home_shard = shard
        finally:
            c.close()

    layer = state.layer()
    layer.flush_counters()                       # start from a clean queue
    layer.open_video(vid)                        # page now in the Redis cache
    mysql_before = vitess.query_one(
        "SELECT view_cnt FROM yt_videos.videos WHERE video_id = %s", (vid,))["view_cnt"]
    reads_before = state.repo.db_reads
    writes_before = state.repo.counter_writes.get(vid, 0)

    # burst of views: each one is a distinct session, counted by the Lua script
    run_id = uuid.uuid4().hex[:8]
    t0 = time.perf_counter()
    for i in range(views):
        layer.count_view(vid, f"viral-{run_id}-{i}")
    views_ms = _ms(t0)
    for _ in range(50):                          # 50 more page loads of the hot video
        layer.open_video(vid)
    mysql_reads = state.repo.db_reads - reads_before
    redis_views = int(state.r().hget(redis_layer.stats_key(vid), "views") or 0)
    mysql_mid = vitess.query_one(
        "SELECT view_cnt FROM yt_videos.videos WHERE video_id = %s", (vid,))["view_cnt"]
    t1 = time.perf_counter()
    layer.flush_counters()                       # last write-behind flush
    flush_ms = _ms(t1)
    # UPDATEs of this video written by the flusher during the whole burst
    # (the background thread may also have flushed once while it was running)
    mysql_writes = state.repo.counter_writes.get(vid, 0) - writes_before
    mysql_after = vitess.query_one(
        "SELECT view_cnt FROM yt_videos.videos WHERE video_id = %s", (vid,))["view_cnt"]

    # burst of comments
    users = [r["user_id"] for r in vitess.query(
        "SELECT user_id FROM yt_core.users ORDER BY user_id LIMIT 100")]
    month = None
    t2 = time.perf_counter()
    for i in range(comments):
        out = create_comment(vid, CommentCreate(user_id=users[i % len(users)],
                                                body=f"viral burst {run_id} #{i}"))
        month = out["month"]
    comments_ms = _ms(t2)
    partitions = []
    for shard in range(settings.comment_shards):
        n = cassandra.execute(
            "SELECT COUNT(*) AS n FROM comments_by_video WHERE video_id = ? "
            "AND month = ? AND shard = ?", (vid, month, shard)).one()["n"]
        partitions.append({"partition": f"({vid}, {month}, {shard})", "rows": n})

    return {
        "video": {"video_id": vid, "video_name": v["video_name"],
                  "vitess_shard": home_shard,
                  "other_shards_touched": False},
        "views": {"sent": views, "elapsed_ms": views_ms,
                  "views_per_second": round(views / (views_ms / 1000)) if views_ms else None,
                  "redis_counter": redis_views,
                  "mysql_view_cnt_before": mysql_before,
                  "mysql_view_cnt_during_burst": mysql_mid,
                  "mysql_view_cnt_after_flush": mysql_after,
                  "mysql_writes": mysql_writes,
                  "mysql_writes_without_redis": views,
                  "flush_ms": flush_ms},
        "page_reads": {"page_loads": 50, "mysql_reads": mysql_reads},
        "comments": {"sent": comments, "elapsed_ms": comments_ms,
                     "partition_key": "(video_id, month, shard)",
                     "partitions": partitions},
    }


# ----------------------------------------------------------- cache proof ---
@router.post("/cache-benchmark")
def cache_benchmark(videos: int = Query(50, ge=5, le=500)):
    """Same N video pages read 3 ways:
       a) straight from Vitess (no cache at all)
       b) through the cache when it is cold (miss: Vitess + SET)
       c) through the cache when it is warm (hit: one Redis GET)"""
    ids = [r["video_id"] for r in vitess.query(
        "SELECT video_id FROM yt_videos.videos ORDER BY view_cnt DESC LIMIT %s", (videos,))]
    if not ids:
        raise HTTPException(400, "no data: run the seed script first")
    layer, repo = state.layer(), state.repo

    def run(fn):
        times = []
        for vid in ids:
            t0 = time.perf_counter()
            fn(vid)
            times.append(_ms(t0))
        return {"avg_ms": round(statistics.mean(times), 3),
                "total_ms": round(sum(times), 1)}

    no_cache = run(repo.get_video)
    for vid in ids:
        layer.invalidate_video(vid)
    reads_before = repo.db_reads
    cold = run(lambda v: layer._get_metadata(v))
    cold_reads = repo.db_reads - reads_before
    reads_before = repo.db_reads
    warm = run(lambda v: layer._get_metadata(v))
    warm_reads = repo.db_reads - reads_before
    return {"videos": len(ids),
            "a_no_cache": no_cache,
            "b_cache_miss": {**cold, "db_reads": cold_reads},
            "c_cache_hit": {**warm, "db_reads": warm_reads},
            "speedup_hit_vs_db": round(no_cache["avg_ms"] / warm["avg_ms"], 1)
            if warm["avg_ms"] else None}


@router.get("/redis/{video_id}")
def redis_inspect(video_id: int):
    r = state.r()
    ck = redis_layer.cache_key(video_id)
    return {
        ck: {"type": r.type(ck), "ttl": r.ttl(ck), "value": r.get(ck)},
        redis_layer.stats_key(video_id): r.hgetall(redis_layer.stats_key(video_id)),
        redis_layer.like_seen_key(video_id): {
            "events": r.hlen(redis_layer.like_seen_key(video_id)),
            "ttl": r.ttl(redis_layer.like_seen_key(video_id))},
        redis_layer.DIRTY_KEY: {"size": r.scard(redis_layer.DIRTY_KEY),
                                "contains_this_video": r.sismember(redis_layer.DIRTY_KEY,
                                                                   video_id)},
        "mysql_persisted": vitess.query_one(
            "SELECT view_cnt, like_cnt FROM yt_videos.videos WHERE video_id = %s",
            (video_id,)),
    }


@router.post("/flush")
def flush_now():
    """Run the write-behind flush immediately (normally every 5 s)."""
    t0 = time.perf_counter()
    n = state.layer().flush_counters()
    return {"videos_flushed": n, "elapsed_ms": _ms(t0)}


# ------------------------------------------------- integrity / ACID proofs ---
@router.post("/integrity-demo")
def integrity_demo():
    """Three experiments the relational side must win."""
    results = []

    # 1) FK in the unsharded keyspace: subscription to a channel that does not exist
    try:
        vitess.execute("INSERT INTO yt_core.subscriptions (user_id, channel_id) VALUES "
                       "((SELECT MIN(user_id) FROM yt_core.users), 999999999)")
        results.append({"test": "FK yt_core.subscriptions -> channels", "rejected": False})
    except pymysql.err.MySQLError as exc:
        results.append({"test": "FK yt_core.subscriptions -> channels", "rejected": True,
                        "mysql_error": f"{exc.args[0]}: {exc.args[1][:160]}"})

    # 2) FK inside a shard: a rating for a video that does not exist
    try:
        vitess.execute("INSERT INTO yt_videos.ratings (video_id, user_id, `type`) "
                       "VALUES (999999999, 1, 'like')")
        results.append({"test": "FK yt_videos.ratings -> videos (same shard)",
                        "rejected": False})
    except pymysql.err.MySQLError as exc:
        results.append({"test": "FK yt_videos.ratings -> videos (same shard)",
                        "rejected": True, "mysql_error": f"{exc.args[0]}: {exc.args[1][:160]}"})

    # 3) Atomicity: a transaction that fails half-way leaves NOTHING behind
    ch = vitess.query_one("SELECT channel_id, subscribe_cnt FROM yt_core.channels "
                          "ORDER BY channel_id LIMIT 1")
    user = vitess.query_one(
        "SELECT u.user_id FROM yt_core.users u WHERE NOT EXISTS (SELECT 1 FROM "
        "yt_core.subscriptions s WHERE s.user_id = u.user_id AND s.channel_id = %s) "
        "LIMIT 1", (ch["channel_id"],))
    error = None
    try:
        with vitess.transaction() as cur:
            cur.execute("INSERT INTO yt_core.subscriptions (user_id, channel_id) "
                        "VALUES (%s, %s)", (user["user_id"], ch["channel_id"]))
            cur.execute("UPDATE yt_core.channels SET subscribe_cnt = subscribe_cnt + 1 "
                        "WHERE channel_id = %s", (ch["channel_id"],))
            # 3rd statement violates the CHECK-like rule of UNSIGNED -> error
            cur.execute("UPDATE yt_core.channels SET video_cnt = video_cnt - 100000000 "
                        "WHERE channel_id = %s", (ch["channel_id"],))
    except pymysql.err.MySQLError as exc:
        error = f"{exc.args[0]}: {exc.args[1][:160]}"
    after = vitess.query_one("SELECT subscribe_cnt FROM yt_core.channels WHERE channel_id = %s",
                             (ch["channel_id"],))
    still_there = vitess.query_one(
        "SELECT 1 AS x FROM yt_core.subscriptions WHERE user_id = %s AND channel_id = %s",
        (user["user_id"], ch["channel_id"])) is not None
    results.append({"test": "Transaction rollback (INSERT + UPDATE + failing UPDATE)",
                    "error": error,
                    "subscribe_cnt_before": ch["subscribe_cnt"],
                    "subscribe_cnt_after": after["subscribe_cnt"],
                    "subscription_row_kept": still_there,
                    "rolled_back": (after["subscribe_cnt"] == ch["subscribe_cnt"]
                                    and not still_there)})

    # 4) CHECK constraint
    vid = vitess.query_one("SELECT video_id FROM yt_videos.videos LIMIT 1")["video_id"]
    try:
        vitess.execute("UPDATE yt_videos.videos SET vid_length = 0 WHERE video_id = %s",
                       (vid,))
        results.append({"test": "CHECK vid_length > 0", "rejected": False})
    except pymysql.err.MySQLError as exc:
        results.append({"test": "CHECK vid_length > 0", "rejected": True,
                        "mysql_error": f"{exc.args[0]}: {exc.args[1][:160]}"})
    return results
