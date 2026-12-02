# CHANGES – unifying the modules into one project

Branch `unified-project`, based on `main` at commit `5d1f6d3` (27 Nov 2026).
Nothing has been pushed to GitHub. `git diff main..unified-project` shows every line.

## 1. Problems found in the original repository

| # | Problem | Where | Fixed by |
|---|---|---|---|
| P1 | Three schemas that did not match: `sql/create_db.sql` (database `youtube`, tables `Users`, `Videos`…), Vitess (`yt_core`/`yt_videos`, lowercase, extra `categories`, `like_cnt`, `category_id`), Redis copy of the first one | `sql/`, `vitess/schemas/`, `redis_module/sql/` | One schema: `db/vitess/yt_core/schema.sql` + `db/vitess/yt_videos/schema.sql` (§3) |
| P2 | The three modules never talked to each other: 3 separate `docker-compose.yml`, Redis tested only on MariaDB, Cassandra API standalone | whole repo | One `docker-compose.yml`, one backend (§4) |
| P3 | Comments stored twice (MySQL `Comments` table **and** Cassandra) | `create_db.sql`, `casandra_module` | Comments only in Cassandra; MySQL table removed |
| P4 | `init_vitess.sh` loaded `schemas/yt_videos_vschema.json`, but the file was named `yt_videos_schema.json` → script crashed | `vitess/init_vitess.sh` | Script removed: Vitess now loads `db/vitess/<keyspace>/` itself at start-up |
| P5 | `categories` declared as a Vitess reference table, written twice by hand, no source | `vitess/` | Reference copy created on every shard by the schema file itself |
| P6 | `View` table PK `(user_id, video_id)`: a user could watch a video only once ever | `create_db.sql` | Views are counted in Redis (one per session) and every playback is logged in Cassandra `watch_history_by_user` |
| P7 | `Playlist` had no title | `create_db.sql` | `playlists.title` added |
| P8 | No `AUTO_INCREMENT` on any id | `create_db.sql` | `AUTO_INCREMENT` in the unsharded keyspace; Vitess **sequence** `video_seq` for the sharded `videos` |
| P9 | No explicit `CREATE INDEX`, no before/after timing | — | 4 `CREATE INDEX` in `yt_videos/schema.sql` + live benchmark (Lab) |
| P10 | Cassandra listing required `?month=` | `casandra_module/app/main.py` | New table `comment_months_by_video` |
| P11 | Every comment like re-read all 16 like partitions (`recount`) | idem | Native `counter` table + `IF NOT EXISTS` (LWT) |
| P12 | `author_name` / `user_id` of comments sent by the client, never checked | idem | Taken from `yt_core.users` (validated) |
| P13 | No user interface | — | Web UI in `backend/app/static/` |
| P14 | Only 20 users / 40 videos of mock data, and only in Vitess | `vitess/demo/seed_and_verify.py` | `backend/scripts/seed.py` fills all databases (~400k rows) |
| P15 | `EXPLAIN FORMAT=vitess` (removed in recent Vitess versions) | idem | `VEXPLAIN QUERIES` / `VEXPLAIN PLAN` |
| P16 | `.DS_Store` files committed, 2-line README, folder typo `casandra_module` | root | Removed / rewritten / renamed |
| P17 | Windows line endings would break files mounted in Linux containers | — | `.gitattributes` (`eol=lf`) |

## 2. Files moved (history kept with `git mv`)

| Before | After |
|---|---|
| `redis_module/redis_layer.py` | `backend/app/redis_layer.py` |
| `redis_module/repository.py` | `backend/app/repository.py` |
| `redis_module/lua/*.lua` | `backend/app/lua/*.lua` (unchanged) |
| `redis_module/redis.conf` | `db/redis/redis.conf` (unchanged) |
| `redis_module/test_redis_layer.py` | `backend/tests/test_redis_layer.py` |
| `redis_module/demo.py` | `backend/scripts/redis_demo.py` |
| `redis_module/DESIGN.md` | `docs/redis_design.md` |
| `casandra_module/app/database.py` | `backend/app/cassandra_db.py` |
| `casandra_module/app/helpers.py` | `backend/app/cassandra_helpers.py` (unchanged) |
| `casandra_module/tests/test_helpers.py` | `backend/tests/test_cassandra_helpers.py` |
| `casandra_module/README.md` | `docs/cassandra.md` |
| `vitess/schemas/yt_core_schema.sql` | `db/vitess/yt_core/schema.sql` |
| `vitess/schemas/yt_core_vschema.json` | `db/vitess/yt_core/vschema.json` |
| `vitess/schemas/yt_videos_schema.sql` | `db/vitess/yt_videos/schema.sql` |
| `vitess/schemas/yt_videos_schema.json` | `db/vitess/yt_videos/vschema.json` |
| `vitess/demo/seed_and_verify.py` | `backend/scripts/seed.py` |
| `sql/create_db.sql` | `docs/original_create_db.sql` (kept as the original MLD, not used) |

## 3. Files deleted (replaced)

| Deleted | Replaced by |
|---|---|
| `casandra_module/app/main.py`, `schemas.py` | `backend/app/routers/comments.py` |
| `casandra_module/app/config.py` | `backend/app/config.py` |
| `casandra_module/{Dockerfile,docker-compose.yml,requirements.txt,.env.example}` | `backend/Dockerfile`, `docker-compose.yml`, `backend/requirements.txt`, `.env.example` |
| `casandra_module/tests/test_deletions.py` | `backend/tests/test_live_stack.py::test_comments_flow` (real Cassandra instead of mocks) |
| `redis_module/{docker-compose.yml,requirements.txt,README.md,.gitignore}` | root files |
| `redis_module/sql/youtube_schema_reference.sql` | the real schema in `db/vitess/` |
| `redis_module/test_mysql_integration.py` | `backend/tests/test_live_stack.py` (real Vitess) |
| `vitess/{docker-compose.yml,init_vitess.sh,important_notice.txt,demo/requirements.txt}` | `docker-compose.yml`, `README.md` |
| `.DS_Store`, `casandra_module/.DS_Store` | — |

## 4. Schema changes (relational)

Mapping from the original MLD (`docs/original_create_db.sql`):

| Original | Now | Keyspace | Changes |
|---|---|---|---|
| `Users` | `users` | yt_core | `BIGINT AUTO_INCREMENT`, `country CHAR(2) NOT NULL` |
| `Channels` | `channels` | yt_core | + `description`; index on `user_id`; counters documented as deliberate denormalization |
| — | `categories` | yt_core + reference copy in yt_videos | new (from the Vitess schema), 10 fixed rows |
| `Tags` | `tags` | yt_core | `AUTO_INCREMENT` |
| `Subscribe` | `subscriptions` | yt_core | + index on `channel_id` |
| `Playlist` | `playlists` | yt_core | + `title` |
| `Contain` | `playlist_videos` | yt_core | + `position`, `added_at`; `video_id` checked by the app (other keyspace) |
| `Videos` | `videos` | yt_videos (sharded) | + `category_id`, `like_cnt`; id from sequence `yt_core.video_seq`; FULLTEXT; 3 indexes |
| `Tagged` | `video_tags` | yt_videos | FK to `videos` (same shard) |
| `Like_Dislike` | `ratings` | yt_videos | PK reordered `(video_id, user_id)` (shard key first); index `idx_ratings_user` |
| `View` | — | — | replaced by Redis counters + Cassandra history (P6) |
| `Comments` | — | — | Cassandra only (P3) |
| — | `channel_video_lookup` | yt_videos | lookup table of the `consistent_lookup` vindex, maintained by Vitess |
| — | `video_seq` | yt_core | Vitess sequence (replaces AUTO_INCREMENT across shards) |

VSchema (`db/vitess/yt_videos/vschema.json`): the `channel_video_lookup` vindex now
maps only `channel_id → keyspace_id` (was `channel_id,video_id`), which is the form
Vitess can use for `WHERE channel_id = ?`. `video_tags` and `ratings` use the same
`xxhash` vindex as `videos` so they are co-located.

## 5. Cassandra changes (`db/cassandra/schema.cql`)

* schema moved out of Python strings into a `.cql` file;
* **new** `comment_months_by_video` (list comments without knowing the month);
* **new** `comment_like_counts` (`counter`) replaces `comment_like_totals` (recount);
* `comment_likes.account_id` renamed `user_id` (same name everywhere);
* **new** `watch_history_by_user` (append-only event log, 1-year TTL).

## 6. Redis changes

* `redis_layer.py`: only the import line changed (`from .repository import …`). The
  design (cache-aside, stampede lock, negative cache, Lua counters, write-behind,
  reconcile) is unchanged.
* `repository.py`: `MySQLRepository` → `VitessRepository` (new table names, shared
  connection pool, `like_cnt` persisted, `channels.total_view_cnt` kept in sync by
  the flush, metadata includes channel name, category and tags).
* New: trending list cached under `cache:trending:{n}` (30 s).

## 7. New files

| File | Purpose |
|---|---|
| `docker-compose.yml` | Vitess + Redis + Cassandra + app, with health checks |
| `backend/app/main.py` | FastAPI app, start-up/shutdown of all connections and of the flusher thread |
| `backend/app/config.py` | all settings (env vars) |
| `backend/app/vitess.py` | connection pool to VTGate, `transaction()` helper |
| `backend/app/state.py` | shared Redis/Vitess objects |
| `backend/app/routers/users.py` | users, liked videos (scatter query), history (Cassandra) |
| `backend/app/routers/channels.py` | channel page (lookup vindex), subscribe/unsubscribe (ACID transaction) |
| `backend/app/routers/videos.py` | trending (cached), search (FULLTEXT), watch, view, like, upload, edit |
| `backend/app/routers/comments.py` | Cassandra comments/replies/likes (from Ayman's `main.py`) |
| `backend/app/routers/lab.py` | proof endpoints: health, stats, shards, routing, index & cache benchmarks, integrity demo, Redis inspector, flush |
| `backend/app/static/*` | the web UI |
| `backend/tests/test_live_stack.py` | 19 end-to-end tests against the running stack |
| `backend/pytest.ini`, `.gitignore`, `.gitattributes`, `.env.example` | tooling |
| `README.md`, `CHANGES.md` | documentation |

## 8. Bugs found and fixed while running the real stack (29 Nov 2026)

| # | Bug | Fix |
|---|---|---|
| B1 | Seed added the same tag twice to a video ("SQL" and "sql" became the same tag id) → duplicate key; Vitess rolled back the partial multi-shard INSERT | `scripts/seed.py` dedupes on tag id |
| B2 | Seed read all 20,000 videos back through VTGate → `Row count exceeded 10000` (Vitess protects itself against huge non-streaming results) | Channel totals computed in Python from the values just written |
| B3 | `pytest.ini` not copied into the Docker image → tests could not import `app` | `backend/Dockerfile` copies it |
| B4 | Ratings too concentrated on a few videos (137k instead of ~300k after dedup) | popularity weight capped for ratings |
| B5 | Routing demo for `channel_id` used the biggest channel, whose videos are on both shards, so it did not show the lookup benefit | uses a 1-video channel |
| B6 | Cassandra driver warnings at start-up (protocol downgrade, no load-balancing policy) | `protocol_version=5`, `TokenAwarePolicy(DCAwareRoundRobinPolicy)` |

## 9. Test results (Docker Desktop 29.9.3, Vitess 25 vttestserver / MySQL 8.4, Redis 7.4, Cassandra 5.0)

* Stack start: Vitess healthy in ~20 s, Cassandra ~50 s; schema + VSchema loaded automatically.
* Seed: 89 s → 5,000 users, 800 channels, 20,000 videos, 298,861 ratings, 37,801
  subscriptions, 1,184 playlists, 20,000 comments, 6,000 replies, 15,000 comment likes,
  50,000 history events.
* `pytest`: **38 passed** (20 unit tests + 18 end-to-end tests against the live databases).
* Lab measurements:
  * index benchmark: 45.8 ms → 0.9 ms (**~50×**), EXPLAIN `ALL` (150k rows, filesort) → `ref` on `idx_ratings_user`;
  * cache benchmark: Vitess ~4.5 ms → Redis hit ~0.2 ms (**18–30×**), 0 DB reads on hits;
  * routing: `video_id` → 1 shard; `channel_id` → lookup table + 1 shard; search/trending → 2 shards (scatter);
  * shards: 9,958 / 10,043 videos, 150,758 / 148,104 ratings (balanced);
  * integrity: FK (both keyspaces), CHECK and transaction rollback all rejected by MySQL.
* Web UI checked in a browser: trending (Redis hit/miss badge), watch page (view counted
  after 5 s, like 66→67, subscribe 39→40, comment posted to Cassandra), Lab cards.

Note: the end-to-end tests write a little data (an "E2E upload" video, a few views and
likes). Run `python -m scripts.seed --reset` before the real demo.

## 10. Schema files restyled (30 Nov 2026)

`db/vitess/yt_core/schema.sql`, `db/vitess/yt_videos/schema.sql` and
`db/cassandra/schema.cql` were reformatted by the AI assistant (Claude) to match
the team's usual SQL style (MLD header with underlined keys, 4-space indentation,
`) ENGINE = InnoDB`, `--  ` comments, one row per line in `INSERT`s, `-- ----`
section separators). **No table, column, key, index or row changed.** Re-verified:
both keyspaces and the Cassandra keyspace were rebuilt from the new files, seed OK,
`pytest` 38 passed.

## 11. Web UI redesign (1 Dec 2026)

`backend/app/static/{index.html,style.css,app.js}` redesigned by the AI assistant (the
guide allows AI for the UI): new design tokens, light/dark toggle, inline SVG icons,
avatars, skeleton loading, page/card/toast/like/bar/count-up animations (respecting
`prefers-reduced-motion`), responsive phone layout. Same API calls and behaviour.
The full prompt describing this UI is in `docs/UI_PROMPT.md`.

## 12. Gaps against the project guide closed (1 Dec 2026)

Checked against `[DEIS] Database Systems Project Guide_vf`. Done by the AI assistant (Claude).

| Guide asks | Was | Now |
|---|---|---|
| Index design on **video search fields** | the only timed index was `idx_ratings_user` (liked videos) | new B-tree `idx_videos_name` (`yt_videos/schema.sql`) + Lab → *Search index benchmark*: title prefix with/without the index, `LIKE '%word%'` scan vs `FULLTEXT` |
| Sharding/partitioning to **isolate viral videos** | not demonstrated | Lab → *Viral video isolation* (`POST /api/lab/viral-simulation`): burst of views + comments on the top video, shows its single Vitess shard, Redis absorbing the writes, 0 MySQL reads, comments spread over the 4 Cassandra partitions |
| `EXPLAIN ANALYZE` | only `EXPLAIN` | every SQL benchmark also returns the `EXPLAIN ANALYZE` tree (shown in the Lab) |

Bug found by the viral test and fixed: `flush_counters` looped `SPOP` until the dirty set
was empty, so while a hot video kept receiving views one flush pass wrote it **58 times**.
It now only takes the ids that were dirty when the pass started (`SCARD` then `SPOP`),
so it writes 1 UPDATE per pass (`redis_layer.py`). `VitessRepository.counter_writes`
counts those UPDATEs for the demo.

Tests: 2 new end-to-end tests (`test_search_benchmark`, `test_viral_simulation`),
`pytest` **40 passed**. Asset version bumped to `?v=3`.
