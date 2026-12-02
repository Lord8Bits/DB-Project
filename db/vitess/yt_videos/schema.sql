--  Keyspace yt_videos (sharded in 2: -80 and 80-, shard key = video_id):
--
--  Videos     ( video_id, video_name, description, vid_length, thumbnail,
--               --------
--               view_cnt, like_cnt, upload_date, channel_id, category_id )
--
--  Video_Tags ( #video_id, tag_id )
--               ---------  ------
--
--  Ratings    ( #video_id, user_id, type, rated_at )
--               ---------  -------
--
--  all the tables here use the same xxhash vindex on video_id, so a video and
--  its likes and tags are always on the SAME shard. that's why the foreign keys
--  to videos still work.
--  channel_id, category_id, tag_id and user_id point to yt_core (another
--  keyspace) so they can't be foreign keys, the app checks them before writing
-- ------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS videos (
    video_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    category_id INT NOT NULL,
    video_name VARCHAR(255) NOT NULL,
    description TEXT,
    vid_length INT UNSIGNED NOT NULL,
    thumbnail VARCHAR(2048),
    view_cnt BIGINT UNSIGNED NOT NULL DEFAULT 0, -- changeed by redis 
    like_cnt BIGINT UNSIGNED NOT NULL DEFAULT 0, -- changeed by redis 
    upload_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (video_id),
    CONSTRAINT chk_videos_length CHECK (vid_length > 0),
    FULLTEXT KEY ft_videos_search (video_name, description)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  this was "Tagged"
CREATE TABLE IF NOT EXISTS video_tags (
    video_id BIGINT NOT NULL,
    tag_id BIGINT NOT NULL,
    PRIMARY KEY (video_id, tag_id),
    CONSTRAINT fk_videotag_video FOREIGN KEY (video_id)
        REFERENCES videos (video_id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  this was "Like_Dislike", one rating per (video, user)
--  this table is the real source for the likes, redis only keeps the live counter
CREATE TABLE IF NOT EXISTS ratings (
    video_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    `type` ENUM('like', 'dislike') NOT NULL,
    rated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (video_id, user_id),
    CONSTRAINT fk_ratings_video FOREIGN KEY (video_id)
        REFERENCES videos (video_id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  lookup table for the consistent_lookup vindex (channel_id -> shard)
--  vitess fills it by itself on every INSERT / DELETE in videos, so
--  "videos of channel X" only goes to the shards that have them
CREATE TABLE IF NOT EXISTS channel_video_lookup (
    channel_id BIGINT NOT NULL,
    keyspace_id VARBINARY(128) NOT NULL,
    PRIMARY KEY (channel_id, keyspace_id)
) ENGINE = InnoDB;

--  reference table: a full copy of yt_core.categories on EVERY shard,
--  so the join videos / categories never leaves the shard
CREATE TABLE IF NOT EXISTS categories (
    category_id INT NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    PRIMARY KEY (category_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
-- ------------------------------------------------------------------------

--  Indexes (query optimization), each one is for a real query of the app:

--  channel page: WHERE channel_id = ? ORDER BY upload_date DESC
CREATE INDEX idx_videos_channel_date ON videos (channel_id, upload_date);

--  browse by category: WHERE category_id = ? ORDER BY upload_date DESC
CREATE INDEX idx_videos_category_date ON videos (category_id, upload_date);

--  search as you type: WHERE video_name LIKE 'Recipe%' ORDER BY video_name
--  (the FULLTEXT ft_videos_search above is for words anywhere in the text)
--  this is the index we drop and create again in the search benchmark
CREATE INDEX idx_videos_name ON videos (video_name);

--  trending: ORDER BY view_cnt DESC LIMIT n (on every shard)
CREATE INDEX idx_videos_views ON videos (view_cnt);

--  "videos I liked": WHERE user_id = ? AND type = 'like' ORDER BY rated_at
--  this is the index we drop and create again in the benchmark of the demo
CREATE INDEX idx_ratings_user ON ratings (user_id, `type`, rated_at);
-- ------------------------------------------------------------------------

--  I inserted the following rows of data:
--  (this file runs on EACH shard, so both shards get the same categories)

INSERT IGNORE INTO categories (category_id, category_name) VALUES
    (1, 'Technology'),
    (2, 'Education'),
    (3, 'Gaming'),
    (4, 'Music'),
    (5, 'Cooking'),
    (6, 'Sports'),
    (7, 'Travel'),
    (8, 'Comedy'),
    (9, 'Science'),
    (10, 'News');
