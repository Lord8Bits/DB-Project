--  Cassandra keyspace youtube_nosql (comments, likes and watch history):
--
--  we designed it query first: one table for each query, and we copy some data
--  on purpose (author_name, video_name...) so every read goes to ONE partition.
--  backend/app/cassandra_db.py runs this file statement by statement at start-up
-- ------------------------------------------------------------------------

CREATE KEYSPACE IF NOT EXISTS youtube_nosql
    WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

--  Q1: newest comments of a video
--  the partition is (video, month, shard):
--      month -> the comments of a viral video don't end up in one huge partition
--      shard -> the writes of one month are spread on N partitions
CREATE TABLE IF NOT EXISTS youtube_nosql.comments_by_video (
    video_id bigint,
    month text,
    shard int,
    comment_id timeuuid,
    user_id bigint,
    author_name text,
    body text,
    created_at timestamp,
    PRIMARY KEY ((video_id, month, shard), comment_id)
) WITH CLUSTERING ORDER BY (comment_id DESC);

--  Q2: which months have comments for a video (newest first)
--  with this the API can show the latest comments without asking for a month
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_months_by_video (
    video_id bigint,
    month text,
    PRIMARY KEY ((video_id), month)
) WITH CLUSTERING ORDER BY (month DESC);

--  Q3: find the partition of a comment from its id (we need it to delete it)
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_locations (
    comment_id timeuuid PRIMARY KEY,
    video_id bigint,
    month text,
    shard int
);

--  Q4: replies of a comment, oldest first
CREATE TABLE IF NOT EXISTS youtube_nosql.replies_by_comment (
    comment_id timeuuid,
    month text,
    shard int,
    reply_id timeuuid,
    user_id bigint,
    author_name text,
    body text,
    reply_to_id timeuuid,
    created_at timestamp,
    PRIMARY KEY ((comment_id, month, shard), reply_id)
) WITH CLUSTERING ORDER BY (reply_id ASC);

CREATE TABLE IF NOT EXISTS youtube_nosql.reply_locations (
    reply_id timeuuid PRIMARY KEY,
    comment_id timeuuid,
    month text,
    shard int
);

--  Q5: who liked a comment (one row per user so liking twice changes nothing)
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_likes (
    comment_id timeuuid,
    shard int,
    user_id bigint,
    liked_at timestamp,
    PRIMARY KEY ((comment_id, shard), user_id)
);

--  Q6: total likes of a comment
--  it's a COUNTER column, so no read before write and no recount
CREATE TABLE IF NOT EXISTS youtube_nosql.comment_like_counts (
    comment_id timeuuid PRIMARY KEY,
    likes counter
);

--  Q7: watch history of a user, newest first (we only append to it)
--  video_name and channel_name are copied here so the history page doesn't
--  need to go to MySQL, the rows expire after 1 year
CREATE TABLE IF NOT EXISTS youtube_nosql.watch_history_by_user (
    user_id bigint,
    watched_at timestamp,
    video_id bigint,
    video_name text,
    channel_name text,
    PRIMARY KEY ((user_id), watched_at, video_id)
) WITH CLUSTERING ORDER BY (watched_at DESC, video_id ASC)
    AND default_time_to_live = 31536000;
