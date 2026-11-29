"""
seed.py : fills Vitess (MySQL), Cassandra and resets Redis with realistic
mock data generated with Faker.

Originally vitess/demo/seed_and_verify.py (Ismail): it seeded 20 users and
40 videos into Vitess only. It now generates every table of the unified
schema in all databases, with skewed popularity (a few videos get most of
the views and likes, like on the real platform), and in bulk (multi-row
INSERTs / concurrent CQL) so 300k+ rows load in a minute or two.

Usage (from the backend/ folder, or inside the app container):
    python -m scripts.seed                 # default sizes
    python -m scripts.seed --reset         # wipe everything first
    python -m scripts.seed --scale 0.2     # small, fast dataset
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from datetime import datetime, timedelta, timezone

from cassandra.concurrent import execute_concurrent_with_args
from cassandra.util import uuid_from_time
from faker import Faker

from app import vitess
from app.cassandra_db import db as cassandra
from app.cassandra_helpers import stable_shard
from app.config import settings
from app.redis_layer import make_client

fake = Faker()
Faker.seed(42)
random.seed(42)

NOW = datetime.now()
COUNTRIES = ["MA", "US", "FR", "DE", "JP", "IN", "BR", "GB", "ES", "EG", "CA", "KR"]
CATEGORIES = [(1, "Technology"), (2, "Education"), (3, "Gaming"), (4, "Music"),
              (5, "Cooking"), (6, "Sports"), (7, "Travel"), (8, "Comedy"),
              (9, "Science"), (10, "News")]
TOPIC_WORDS = {
    1: ["laptop", "smartphone", "AI", "programming", "Linux", "review", "setup", "database"],
    2: ["math", "history", "physics", "lesson", "exam", "tutorial", "course", "SQL"],
    3: ["gameplay", "speedrun", "Minecraft", "walkthrough", "boss fight", "esports"],
    4: ["live", "cover", "official video", "acoustic", "remix", "concert", "music"],
    5: ["recipe", "tagine", "pasta", "baking", "street food", "couscous", "dessert"],
    6: ["football", "highlights", "training", "marathon", "basketball", "workout"],
    7: ["Marrakech", "Tokyo", "vlog", "road trip", "hiking", "Paris", "travel guide"],
    8: ["sketch", "prank", "stand-up", "parody", "funny moments", "reaction"],
    9: ["space", "black hole", "chemistry", "experiment", "biology", "quantum"],
    10: ["breaking", "analysis", "interview", "debate", "weekly news", "report"],
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def batched_insert(table: str, columns: list[str], rows: list[tuple], batch: int = 1000,
                   ignore: bool = False) -> None:
    """Multi-row INSERT through VTGate. For sharded tables VTGate splits each
    statement by shard on its own."""
    if not rows:
        return
    cols = ", ".join(f"`{c}`" for c in columns)
    one = "(" + ", ".join(["%s"] * len(columns)) + ")"
    verb = "INSERT IGNORE" if ignore else "INSERT"
    with vitess.conn() as c, c.cursor() as cur:
        for i in range(0, len(rows), batch):
            chunk = rows[i:i + batch]
            sql = f"{verb} INTO {table} ({cols}) VALUES " + ", ".join([one] * len(chunk))
            cur.execute(sql, [v for row in chunk for v in row])


def random_date(start: datetime, end: datetime) -> datetime:
    span = (end - start).total_seconds()
    return start + timedelta(seconds=random.random() * max(span, 1))


# ------------------------------------------------------------------ reset ---
def reset_all() -> None:
    log("reset: truncating Vitess tables")
    with vitess.conn() as c, c.cursor() as cur:
        cur.execute("SET foreign_key_checks = 0")
        for t in ["yt_videos.video_tags", "yt_videos.ratings", "yt_videos.videos",
                  "yt_videos.channel_video_lookup",
                  "yt_core.playlist_videos", "yt_core.playlists", "yt_core.subscriptions",
                  "yt_core.channels", "yt_core.tags", "yt_core.users"]:
            cur.execute(f"TRUNCATE TABLE {t}")
        cur.execute("SET foreign_key_checks = 1")
    log("reset: truncating Cassandra tables")
    for t in ["comments_by_video", "comment_months_by_video", "comment_locations",
              "replies_by_comment", "reply_locations", "comment_likes",
              "comment_like_counts", "watch_history_by_user"]:
        cassandra.execute(f"TRUNCATE {t}")


# ------------------------------------------------------------------- main ---
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="wipe all data first")
    ap.add_argument("--scale", type=float, default=1.0, help="multiply all sizes")
    args = ap.parse_args()
    s = args.scale
    n_users, n_channels, n_videos = int(5000 * s), int(800 * s), int(20000 * s)
    n_ratings, n_subs = int(300000 * s), int(40000 * s)
    n_comments, n_replies = int(20000 * s), int(6000 * s)
    n_comment_likes, n_history = int(15000 * s), int(50000 * s)

    t_start = time.perf_counter()
    vitess.wait_until_ready()
    cassandra.connect()

    if args.reset:
        reset_all()
    elif vitess.query_one("SELECT COUNT(*) AS n FROM yt_core.users")["n"] > 0:
        log("database already contains data: use --reset to re-seed. Nothing done.")
        return

    # ---- yt_core ---------------------------------------------------------
    # categories: static rows created by db/vitess/*/schema.sql (in yt_core and
    # as a reference copy on every yt_videos shard), nothing to insert here.
    log(f"{n_users} users")
    users = []
    used_names = set()
    for uid in range(1, n_users + 1):
        name = fake.user_name()
        while name in used_names:
            name = f"{fake.user_name()}{random.randint(1, 9999)}"
        used_names.add(name)
        users.append((uid, name[:50], f"{name}{uid}@example.com"[:254],
                      random.choice(COUNTRIES),
                      random_date(NOW - timedelta(days=6 * 365), NOW - timedelta(days=30)),
                      fake.date_of_birth(minimum_age=13, maximum_age=70)))
    batched_insert("yt_core.users",
                   ["user_id", "username", "email", "country", "join_date", "birthday"], users)

    log(f"{n_channels} channels")
    owners = random.sample(range(1, n_users + 1), n_channels)
    channels = []
    for ch_id, owner in enumerate(owners, start=1):
        channels.append((ch_id, owner, f"{fake.catch_phrase()} TV"[:100],
                         fake.sentence(nb_words=12), random.choice(COUNTRIES),
                         random_date(NOW - timedelta(days=5 * 365), NOW - timedelta(days=60))))
    batched_insert("yt_core.channels", ["channel_id", "user_id", "channel_name",
                                        "description", "country", "creation_date"], channels)
    channel_created = {c[0]: c[5] for c in channels}

    log("tags")
    tag_names = sorted({w.lower() for words in TOPIC_WORDS.values() for w in words}
                       | {fake.word().lower() for _ in range(150)})
    batched_insert("yt_core.tags", ["tag_id", "tag_name"],
                   [(i, t) for i, t in enumerate(tag_names, start=1)])
    tag_id = {t: i for i, t in enumerate(tag_names, start=1)}

    # ---- yt_videos (sharded) ----------------------------------------------
    log(f"{n_videos} videos (ids reserved from the Vitess sequence)")
    first = vitess.query_one(f"SELECT NEXT {n_videos} VALUES FROM yt_core.video_seq")
    first_id = int(list(first.values())[0])
    # Channel popularity follows a power law: few big channels.
    ch_weights = [random.paretovariate(1.2) for _ in channels]
    video_channels = random.choices([c[0] for c in channels], weights=ch_weights, k=n_videos)
    videos, video_tags, popularity = [], [], []
    for i in range(n_videos):
        vid = first_id + i
        ch = video_channels[i]
        cat = random.randint(1, len(CATEGORIES))
        words = TOPIC_WORDS[cat]
        title = f"{random.choice(words).title()} {fake.sentence(nb_words=4).rstrip('.')} " \
                f"{random.choice(words)}"
        pop = random.paretovariate(1.1)                     # heavy tail
        views = int(min(pop * 120, 50_000_000))
        popularity.append(pop)
        videos.append((vid, ch, cat, title[:255], fake.paragraph(nb_sentences=3),
                       random.randint(30, 3600), f"https://picsum.photos/seed/yt{vid}/320/180",
                       views, random_date(channel_created[ch], NOW)))
        # dedupe on the tag id (names are lower-cased: "SQL" and "sql" are one tag)
        for tid in {tag_id[t.lower()] for t in
                    random.sample(words, k=min(2, len(words))) + [random.choice(tag_names)]}:
            video_tags.append((vid, tid))
    batched_insert("yt_videos.videos", ["video_id", "channel_id", "category_id", "video_name",
                                        "description", "vid_length", "thumbnail", "view_cnt",
                                        "upload_date"], videos, batch=500)
    batched_insert("yt_videos.video_tags", ["video_id", "tag_id"], video_tags)
    video_ids = [v[0] for v in videos]
    video_info = {v[0]: v for v in videos}

    log(f"~{n_ratings} ratings (likes / dislikes), weighted by popularity")
    pairs = set()
    # popularity is capped for ratings: with the raw heavy tail most draws hit
    # the same few videos and become duplicate (video, user) pairs.
    chosen_videos = random.choices(video_ids, weights=[min(p, 20) for p in popularity],
                                   k=n_ratings)
    chosen_users = random.choices(range(1, n_users + 1), k=n_ratings)
    ratings = []
    for vid, uid in zip(chosen_videos, chosen_users):
        if (vid, uid) in pairs:
            continue
        pairs.add((vid, uid))
        kind = "like" if random.random() < 0.93 else "dislike"
        ratings.append((vid, uid, kind, random_date(video_info[vid][8], NOW)))
    batched_insert("yt_videos.ratings", ["video_id", "user_id", "type", "rated_at"], ratings)

    log("denormalized counters: videos.like_cnt / view_cnt sanity, channels.*_cnt")
    likes_per_video: dict[int, int] = {}
    for vid, _, kind, _ in ratings:
        if kind == "like":
            likes_per_video[vid] = likes_per_video.get(vid, 0) + 1
    views_now = {vid: info[7] for vid, info in video_info.items()}
    with vitess.conn() as c, c.cursor() as cur:
        upd = []
        for vid, n in likes_per_video.items():
            views_now[vid] = max(video_info[vid][7], n * 3)        # views >= likes
            upd.append((n, views_now[vid], vid))
        for i in range(0, len(upd), 1000):
            cur.executemany("UPDATE yt_videos.videos SET like_cnt = %s, view_cnt = %s "
                            "WHERE video_id = %s", upd[i:i + 1000])

    log(f"~{n_subs} subscriptions")
    subs = set()
    sub_rows = []
    sub_channels = random.choices([c[0] for c in channels], weights=ch_weights, k=n_subs)
    for ch in sub_channels:
        uid = random.randint(1, n_users)
        if (uid, ch) in subs:
            continue
        subs.add((uid, ch))
        sub_rows.append((uid, ch, random_date(channel_created[ch], NOW)))
    batched_insert("yt_core.subscriptions", ["user_id", "channel_id", "subscribed_at"],
                   sub_rows)
    with vitess.transaction() as cur:
        cur.execute("UPDATE yt_core.channels c SET "
                    "subscribe_cnt = (SELECT COUNT(*) FROM yt_core.subscriptions s "
                    "WHERE s.channel_id = c.channel_id)")
    # video_cnt / total_view_cnt: aggregated in Python from the values we
    # just wrote (reading 20k rows back through VTGate would hit its 10,000-row
    # limit for non-streaming queries).
    per_channel: dict[int, list[int]] = {}
    for vid, info in video_info.items():
        agg = per_channel.setdefault(info[1], [0, 0])
        agg[0] += 1
        agg[1] += views_now[vid]
    with vitess.conn() as c, c.cursor() as cur:
        cur.executemany("UPDATE yt_core.channels SET video_cnt = %s, total_view_cnt = %s "
                        "WHERE channel_id = %s",
                        [(a[0], a[1], ch) for ch, a in per_channel.items()])

    log("playlists")
    videos_by_channel: dict[int, list[int]] = {}
    for vid, info in video_info.items():
        videos_by_channel.setdefault(info[1], []).append(vid)
    playlists, plv = [], []
    pid = 0
    for ch, vids in videos_by_channel.items():
        for _ in range(random.randint(0, 3)):
            pid += 1
            members = random.sample(vids, k=min(len(vids), random.randint(2, 15)))
            playlists.append((pid, ch, fake.sentence(nb_words=3).rstrip(".")[:150],
                              random_date(channel_created[ch], NOW), len(members)))
            plv.extend((pid, vid, pos) for pos, vid in enumerate(members, start=1))
    batched_insert("yt_core.playlists", ["playlist_id", "channel_id", "title",
                                         "creation_date", "video_cnt"], playlists)
    batched_insert("yt_core.playlist_videos", ["playlist_id", "video_id", "position"], plv)

    # ---- Cassandra -----------------------------------------------------------
    session = cassandra.session
    username = {u[0]: u[1] for u in users}
    channel_name = {c[0]: c[2] for c in channels}

    log(f"{n_comments} comments + {n_replies} replies + {n_comment_likes} comment likes "
        "(Cassandra)")
    ins_comment = cassandra.prepare(
        "INSERT INTO comments_by_video (video_id, month, shard, comment_id, user_id, "
        "author_name, body, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
    ins_month = cassandra.prepare(
        "INSERT INTO comment_months_by_video (video_id, month) VALUES (?, ?)")
    ins_loc = cassandra.prepare(
        "INSERT INTO comment_locations (comment_id, video_id, month, shard) VALUES (?, ?, ?, ?)")
    comment_rows, month_rows, loc_rows, comments = [], set(), [], []
    for vid in random.choices(video_ids, weights=popularity, k=n_comments):
        ts = random_date(max(video_info[vid][8], NOW - timedelta(days=365)), NOW)
        ts_utc = ts.replace(tzinfo=timezone.utc)
        cid = uuid_from_time(ts_utc)
        month = ts.strftime("%Y-%m")
        shard = stable_shard(cid, settings.comment_shards)
        uid = random.randint(1, n_users)
        comment_rows.append((vid, month, shard, cid, uid, username[uid],
                             fake.sentence(nb_words=random.randint(4, 25)), ts_utc))
        month_rows.add((vid, month))
        loc_rows.append((cid, vid, month, shard))
        comments.append((cid, month, shard, ts))
    execute_concurrent_with_args(session, ins_comment, comment_rows, concurrency=100)
    execute_concurrent_with_args(session, ins_month, list(month_rows), concurrency=100)
    execute_concurrent_with_args(session, ins_loc, loc_rows, concurrency=100)

    ins_reply = cassandra.prepare(
        "INSERT INTO replies_by_comment (comment_id, month, shard, reply_id, user_id, "
        "author_name, body, reply_to_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)")
    ins_rloc = cassandra.prepare(
        "INSERT INTO reply_locations (reply_id, comment_id, month, shard) VALUES (?, ?, ?, ?)")
    reply_rows, rloc_rows = [], []
    for cid, month, shard, ts in random.choices(comments, k=n_replies):
        rts = random_date(ts, NOW).replace(tzinfo=timezone.utc)
        rid = uuid_from_time(rts)
        uid = random.randint(1, n_users)
        reply_rows.append((cid, month, shard, rid, uid, username[uid],
                           fake.sentence(nb_words=random.randint(3, 15)), None, rts))
        rloc_rows.append((rid, cid, month, shard))
    execute_concurrent_with_args(session, ins_reply, reply_rows, concurrency=100)
    execute_concurrent_with_args(session, ins_rloc, rloc_rows, concurrency=100)

    ins_clike = cassandra.prepare(
        "INSERT INTO comment_likes (comment_id, shard, user_id, liked_at) VALUES (?, ?, ?, ?)")
    inc_clike = cassandra.prepare(
        "UPDATE comment_like_counts SET likes = likes + 1 WHERE comment_id = ?")
    clike_pairs = set()
    for cid, *_ in random.choices(comments, k=n_comment_likes):
        clike_pairs.add((cid, random.randint(1, n_users)))
    execute_concurrent_with_args(
        session, ins_clike,
        [(cid, stable_shard(str(uid), settings.like_shards), uid,
          datetime.now(timezone.utc)) for cid, uid in clike_pairs], concurrency=100)
    # counters are not idempotent: one increment per DISTINCT (comment, user)
    execute_concurrent_with_args(session, inc_clike, [(cid,) for cid, _ in clike_pairs],
                                 concurrency=100)

    log(f"{n_history} watch-history events (Cassandra)")
    ins_hist = cassandra.prepare(
        "INSERT INTO watch_history_by_user (user_id, watched_at, video_id, video_name, "
        "channel_name) VALUES (?, ?, ?, ?, ?)")
    hist = []
    for vid in random.choices(video_ids, weights=popularity, k=n_history):
        info = video_info[vid]
        hist.append((random.randint(1, n_users),
                     random_date(max(info[8], NOW - timedelta(days=90)), NOW)
                     .replace(tzinfo=timezone.utc),
                     vid, info[3], channel_name[info[1]]))
    execute_concurrent_with_args(session, ins_hist, hist, concurrency=100)

    # ---- Redis -----------------------------------------------------------------
    log("Redis: FLUSHDB (caches and counters are rebuilt from the databases on demand)")
    make_client(settings.redis_url).flushdb()

    cassandra.close()
    log(f"done in {time.perf_counter() - t_start:.1f}s: {len(users)} users, "
        f"{len(channels)} channels, {len(videos)} videos, {len(ratings)} ratings, "
        f"{len(sub_rows)} subscriptions, {len(playlists)} playlists, "
        f"{len(comment_rows)} comments, {len(reply_rows)} replies, "
        f"{len(clike_pairs)} comment likes, {len(hist)} history events")


if __name__ == "__main__":
    sys.exit(main())
