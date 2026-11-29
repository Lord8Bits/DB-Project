-- =====================================================================
-- Cassandra keyspace youtube_nosql : high-velocity / append-heavy data
-- ---------------------------------------------------------------------
-- Query-first design: one table per query, data duplicated on purpose
-- (author_name, video_name...) so every read hits ONE partition.
-- Executed statement by statement by backend/app/cassandra_db.py at start-up
-- (statements are separated by ';').
-- =====================================================================

CREATE KEYSPACE IF NOT EXISTS youtube_nosql
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

-- Q1: newest comments of a video. Partition = (video, month, shard):
--     month  -> a viral video's comments do not pile into one huge partition
--     shard  -> writes of one month are spread over N partitions
CREATE TABLE IF NOT EXISTS youtube_nosql.comments_by_video (
    video_id     bigint,
    month        text,
    shard        int,
    comment_id   timeuuid,
    user_id      bigint,
    author_name  text,
    body         text,
    created_at   timestamp,
    PRIMARY KEY ((video_id, month, shard), comment_id)
) WITH CLUSTERING ORDER BY (comment_id DESC);

-- Q2: which months have comments for a video (newest first). Lets the API
--     list "latest comments" without the client having to pass a month.
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_months_by_video (
    video_id  bigint,
    month     text,
    PRIMARY KEY ((video_id), month)
) WITH CLUSTERING ORDER BY (month DESC);

-- Q3: find a comment's partition from its id (needed to delete it).
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_locations (
    comment_id  timeuuid PRIMARY KEY,
    video_id    bigint,
    month       text,
    shard       int
);

-- Q4: replies of a comment, oldest first.
CREATE TABLE IF NOT EXISTS youtube_nosql.replies_by_comment (
    comment_id   timeuuid,
    month        text,
    shard        int,
    reply_id     timeuuid,
    user_id      bigint,
    author_name  text,
    body         text,
    reply_to_id  timeuuid,
    created_at   timestamp,
    PRIMARY KEY ((comment_id, month, shard), reply_id)
) WITH CLUSTERING ORDER BY (reply_id ASC);

CREATE TABLE IF NOT EXISTS youtube_nosql.reply_locations (
    reply_id    timeuuid PRIMARY KEY,
    comment_id  timeuuid,
    month       text,
    shard       int
);

-- Q5: who liked a comment (one row per user => liking twice is idempotent).
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_likes (
    comment_id  timeuuid,
    shard       int,
    user_id     bigint,
    liked_at    timestamp,
    PRIMARY KEY ((comment_id, shard), user_id)
);

-- Q6: like total of a comment. Native Cassandra COUNTER column: increments
--     are commutative, no read-before-write, no full recount.
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_like_counts (
    comment_id  timeuuid PRIMARY KEY,
    likes       counter
);

-- Q7: a user's watch history, newest first (append-only event log).
--     video_name / channel_name are copied in so the history page needs no
--     join with MySQL.
CREATE TABLE IF NOT EXISTS youtube_nosql.watch_history_by_user (
    user_id       bigint,
    watched_at    timestamp,
    video_id      bigint,
    video_name    text,
    channel_name  text,
    PRIMARY KEY ((user_id), watched_at, video_id)
) WITH CLUSTERING ORDER BY (watched_at DESC, video_id ASC)
  AND default_time_to_live = 31536000;
