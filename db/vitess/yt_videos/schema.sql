-- =====================================================================
-- Keyspace yt_videos  (SHARDED in 2: -80 and 80-, shard key = video_id)
-- ---------------------------------------------------------------------
-- Every table here is sharded by video_id with the same xxhash vindex, so
-- a video and all of its likes / tags live on the SAME shard. That is why
-- the foreign keys to videos below still work: parent and child rows are
-- always inside the same MySQL instance.
--
-- References to yt_core (users, channels, tags, categories) are in another
-- keyspace: they cannot be MySQL foreign keys and are validated by the
-- application before writing (see backend/app/routers/*.py).
-- =====================================================================

CREATE TABLE IF NOT EXISTS videos (
    video_id     BIGINT          NOT NULL,
    channel_id   BIGINT          NOT NULL,
    category_id  INT             NOT NULL,
    video_name   VARCHAR(255)    NOT NULL,
    description  TEXT,
    vid_length   INT UNSIGNED    NOT NULL,
    thumbnail    VARCHAR(2048),
    view_cnt     BIGINT UNSIGNED NOT NULL DEFAULT 0,  -- written back by Redis (write-behind)
    like_cnt     BIGINT UNSIGNED NOT NULL DEFAULT 0,  -- written back by Redis (write-behind)
    upload_date  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (video_id),
    CONSTRAINT chk_videos_length CHECK (vid_length > 0),
    FULLTEXT KEY ft_videos_search (video_name, description)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Was "Tagged".
CREATE TABLE IF NOT EXISTS video_tags (
    video_id  BIGINT NOT NULL,
    tag_id    BIGINT NOT NULL,
    PRIMARY KEY (video_id, tag_id),
    CONSTRAINT fk_videotag_video FOREIGN KEY (video_id)
        REFERENCES videos (video_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Was "Like_Dislike". One rating per (video, user). Source of truth for likes;
-- Redis keeps the live counter, videos.like_cnt is the persisted copy.
CREATE TABLE IF NOT EXISTS ratings (
    video_id  BIGINT                   NOT NULL,
    user_id   BIGINT                   NOT NULL,
    `type`    ENUM('like', 'dislike')  NOT NULL,
    rated_at  DATETIME                 NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (video_id, user_id),
    CONSTRAINT fk_ratings_video FOREIGN KEY (video_id)
        REFERENCES videos (video_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Lookup table of the consistent_lookup vindex: channel_id -> shard.
-- Vitess fills it automatically on every INSERT/DELETE in videos, so a
-- "videos of channel X" query only visits the shards that hold them.
CREATE TABLE IF NOT EXISTS channel_video_lookup (
    channel_id   BIGINT         NOT NULL,
    keyspace_id  VARBINARY(128) NOT NULL,
    PRIMARY KEY (channel_id, keyspace_id)
) ENGINE=InnoDB;

-- Reference table: a full copy of yt_core.categories on EVERY shard, so a
-- join videos <-> categories never leaves the shard.
CREATE TABLE IF NOT EXISTS categories (
    category_id    INT          NOT NULL,
    category_name  VARCHAR(100) NOT NULL,
    PRIMARY KEY (category_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Secondary indexes (query optimisation). Each one serves a real query:
-- ---------------------------------------------------------------------
-- channel page:      WHERE channel_id = ? ORDER BY upload_date DESC
CREATE INDEX idx_videos_channel_date  ON videos (channel_id, upload_date);
-- category browse:   WHERE category_id = ? ORDER BY upload_date DESC
CREATE INDEX idx_videos_category_date ON videos (category_id, upload_date);
-- trending:          ORDER BY view_cnt DESC LIMIT n (on every shard)
CREATE INDEX idx_videos_views         ON videos (view_cnt);
-- "videos I liked":  WHERE user_id = ? AND type = 'like' ORDER BY rated_at
-- (this is the index dropped/re-created by the live benchmark)
CREATE INDEX idx_ratings_user         ON ratings (user_id, `type`, rated_at);

-- This file is executed on EACH shard, so the reference copy of the
-- categories is created on both shards (same rows as yt_core.categories).
INSERT IGNORE INTO categories (category_id, category_name) VALUES
  (1, 'Technology'), (2, 'Education'), (3, 'Gaming'), (4, 'Music'), (5, 'Cooking'),
  (6, 'Sports'), (7, 'Travel'), (8, 'Comedy'), (9, 'Science'), (10, 'News');
