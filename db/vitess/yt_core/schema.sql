--  Keyspace yt_core (unsharded, 1 MySQL 8.4 shard behind Vitess):
--
--  Users         ( user_id, username, email, country, join_date, birthday )
--                  -------
--
--  Channels      ( channel_id, channel_name, description, country, creation_date,
--                  ----------
--                  subscribe_cnt, video_cnt, total_view_cnt, #user_id )
--
--  Categories    ( category_id, category_name )
--                  -----------
--
--  Tags          ( tag_id, tag_name )
--                  ------
--
--  Subscriptions ( #user_id, #channel_id, subscribed_at )
--                  --------  -----------
--
--  Playlists     ( playlist_id, title, creation_date, video_cnt, #channel_id )
--                  -----------
--
--  Playlist_Videos ( #playlist_id, video_id, position, added_at )
--                    ------------  --------
--
--  everything here is on ONE shard so MySQL checks all the foreign keys and
--  every transaction is a normal ACID transaction (InnoDB)
-- ------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT NOT NULL AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL,
    email VARCHAR(254) NOT NULL,
    country CHAR(2) NOT NULL,
    join_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    birthday DATE NULL,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_username (username),
    UNIQUE KEY uq_users_email (email)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  one user can have many channels (like on youtube)
--  subscribe_cnt, video_cnt and total_view_cnt are denormalized on purpose,
--  they are updated in the same transaction as the row that changes them
CREATE TABLE IF NOT EXISTS channels (
    channel_id BIGINT NOT NULL AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    channel_name VARCHAR(100) NOT NULL,
    description VARCHAR(1000) NULL,
    country CHAR(2) NOT NULL,
    creation_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    subscribe_cnt BIGINT UNSIGNED NOT NULL DEFAULT 0,
    video_cnt INT UNSIGNED NOT NULL DEFAULT 0,
    total_view_cnt BIGINT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (channel_id),
    KEY idx_channels_user_id (user_id),
    CONSTRAINT fk_channels_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS categories (
    category_id INT NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_name (category_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS tags (
    tag_id BIGINT NOT NULL AUTO_INCREMENT,
    tag_name VARCHAR(100) NOT NULL,
    PRIMARY KEY (tag_id),
    UNIQUE KEY uq_tags_name (tag_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  this was "Subscribe" in our first MLD
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    subscribed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, channel_id),
    KEY idx_subscriptions_channel (channel_id),
    CONSTRAINT fk_sub_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_sub_channel FOREIGN KEY (channel_id)
        REFERENCES channels (channel_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  this was "Playlist", I added the title because it didn't have one
CREATE TABLE IF NOT EXISTS playlists (
    playlist_id BIGINT NOT NULL AUTO_INCREMENT,
    channel_id BIGINT NOT NULL,
    title VARCHAR(150) NOT NULL,
    creation_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    video_cnt INT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (playlist_id),
    KEY idx_playlists_channel (channel_id),
    CONSTRAINT fk_playlist_channel FOREIGN KEY (channel_id)
        REFERENCES channels (channel_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  this was "Contain"
--  video_id is in yt_videos.videos which is another keyspace (sharded),
--  MySQL can't do a foreign key between shards so the app checks it
CREATE TABLE IF NOT EXISTS playlist_videos (
    playlist_id BIGINT NOT NULL,
    video_id BIGINT NOT NULL,
    position INT UNSIGNED NOT NULL,
    added_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (playlist_id, video_id),
    CONSTRAINT fk_plv_playlist FOREIGN KEY (playlist_id)
        REFERENCES playlists (playlist_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

--  vitess sequence: it gives the video_id values for the sharded videos table
--  (AUTO_INCREMENT doesn't work across shards)
CREATE TABLE IF NOT EXISTS video_seq (
    id INT NOT NULL,
    next_id BIGINT NOT NULL,
    cache BIGINT NOT NULL,
    PRIMARY KEY (id)
) ENGINE = InnoDB COMMENT 'vitess_sequence';
-- ------------------------------------------------------------------------

--  I inserted the following rows of data:

INSERT IGNORE INTO video_seq (id, next_id, cache) VALUES
    (0, 1, 1000);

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
