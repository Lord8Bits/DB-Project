# OURTUBE – replicating YouTube's data layer

ENSIASD · First year · Database Systems project (Prof. S. El-Ateif), 2026-2027.

We replicate, at student scale, the **polyglot persistence** behind YouTube:

| Database | Role in our replica | Why this database |
|---|---|---|
| **Vitess + MySQL 8.4** | Users, channels, subscriptions, playlists, tags (keyspace `yt_core`, unsharded) and videos, ratings, video tags (keyspace `yt_videos`, **2 shards** by `video_id`) | ACID, foreign keys, 3NF; Vitess is what YouTube built to shard MySQL |
| **Redis 7** | Video metadata cache (cache-aside), trending cache, live view/like counters (atomic Lua), write-behind to MySQL | Sub-millisecond reads, atomic counters |
| **Cassandra 5** | Comments, replies, comment likes (counters), watch history | Append-heavy, write-scalable, query-first partitions |

A FastAPI backend talks to the three databases; a small web UI (served by the
same backend) is used for the demo.

```
 Browser (web UI)
      │  HTTP/JSON
      ▼
 FastAPI backend (backend/app) ──────────────┬───────────────────────────┐
      │ MySQL protocol                       │ RESP                      │ CQL
      ▼                                      ▼                           ▼
 VTGate (Vitess)                          Redis                     Cassandra
   ├── yt_core   (1 shard)                cache:video:{id}          comments_by_video
   └── yt_videos (-80 | 80-)              video:{id}:stats          replies_by_comment
        videos, ratings, video_tags,      stats:dirty ──flush 5s──▶ comment_like_counts
        channel_video_lookup,                (UPDATE videos)        watch_history_by_user
        categories (reference)
```

## Run it

Requirements: **Docker Desktop** (with WSL2 on Windows), ~4 GB of free RAM.

```powershell
docker compose up -d --build
```

The first start takes a few minutes (images download, Cassandra boots in ~1–2 min).
Check that every container is `healthy`:

```powershell
docker compose ps
```

Fill the databases with mock data (Faker): about 5,000 users, 800 channels,
20,000 videos, ~300,000 ratings, 40,000 subscriptions, 20,000 comments and 50,000
history events. It takes about 1.5 minutes:

```powershell
docker compose exec app python -m scripts.seed
```

Open **http://localhost:8000**. Other URLs:

* API docs (Swagger): http://localhost:8000/docs
* Vitess status page: http://localhost:15000
* VTGate with any MySQL client: `mysql -h 127.0.0.1 -P 15003 -u root` (no password)

Useful commands:

```powershell
docker compose exec app python -m scripts.seed --reset     # wipe + re-seed
docker compose exec app pytest -q                          # unit + end-to-end tests (then re-seed with --reset before a demo)
docker compose exec redis redis-cli                        # look at Redis keys
docker compose exec cassandra cqlsh -k youtube_nosql       # look at Cassandra
docker compose down          # stop (data kept in volumes)
docker compose down -v       # stop and delete all data
```

> Vitess runs in `vttestserver` (one container emulating a full cluster). Its data is
> **not persistent**: after `docker compose down` / restart, run the seed again.

## Repository layout

```
docker-compose.yml          the whole stack
db/
  vitess/yt_core/           schema.sql + vschema.json  (unsharded keyspace)
  vitess/yt_videos/         schema.sql + vschema.json  (sharded keyspace)
  redis/redis.conf          persistence + eviction policy
  cassandra/schema.cql      keyspace + tables
backend/
  app/main.py               FastAPI app, start-up of the 3 connections + flusher
  app/vitess.py             MySQL-protocol connection pool to VTGate, transactions
  app/redis_layer.py        cache-aside, counters, write-behind  (+ app/lua/*.lua)
  app/repository.py         the SQL used by the Redis layer
  app/cassandra_db.py       Cassandra session, schema bootstrap, prepared statements
  app/routers/              users, channels, videos, comments, lab (proof endpoints)
  app/static/               the web UI (HTML/CSS/JS, no build step)
  scripts/seed.py           Faker data generator for all databases
  scripts/redis_demo.py     standalone Redis demo (Brahim)
  tests/                    unit tests (no DB needed) + live end-to-end tests
docs/                       design notes, original MLD, AI usage
CHANGES.md                  every change made while unifying the modules
```

## What to show in the demo (Presentation 4)

| Guide requirement | Where in the UI | What happens |
|---|---|---|
| Complex SQL DML/DDL | Watch page: Subscribe, Like; Create channel page; Upload page; Home category chips; Lab → *Index benchmark* | Transactions in `yt_core`, upserts in sharded `ratings`, `DROP/CREATE INDEX` through VTGate |
| ACID + foreign keys | Lab → *Integrity & ACID* | FK violation, CHECK violation and a rolled-back transaction, live |
| NoSQL, high-velocity data | Watch page comments / replies / comment likes; History page | Cassandra partitions per (video, month, shard); counters; LWT |
| Query optimization | Lab → *Index benchmark*, *Cache benchmark* | EXPLAIN `ALL` vs `ref`, timing with/without index; cache hit vs Vitess |
| Index on video search fields | Lab → *Search index benchmark* | title prefix with/without `idx_videos_name`, `LIKE '%word%'` scan vs `FULLTEXT`, `EXPLAIN ANALYZE` plans |
| Isolating a viral video | Lab → *Viral video isolation* | 2,000 views → 1 MySQL UPDATE (Redis), 0 MySQL reads (cache), 200 comments spread over 4 Cassandra partitions, 1 Vitess shard |
| Sharding (our slides) | Lab → *Vitess query routing*, *Shard distribution* | `VEXPLAIN QUERIES` shows 1 shard vs scatter; rows per shard |
| Caching layer | Home (“Redis HIT” badge), watch page badges, Lab → *Redis inspector* | cache-aside, TTL, counters, write-behind flush |

## Consistency across databases (retrospective)

* **Inside `yt_core`** (one shard): real ACID transactions and foreign keys.
* **Inside one `yt_videos` shard**: a video and its ratings/tags are co-located, so
  FKs to `videos` are enforced by MySQL.
* **Across keyspaces / databases** (e.g. `ratings.user_id` → `users`, Cassandra
  `user_id`): MySQL cannot enforce them; the API validates before writing
  (`require_user`). Uploading a video writes in two keyspaces without 2PC (best-effort).
* **Redis ↔ MySQL**: MySQL `ratings` is the source of truth for likes; Redis holds the
  live counters and flushes them every 5 s (`stats:dirty`); `reconcile_likes`
  repairs drift. Views are only in Redis until the next flush (≤ 5 s of loss on a crash,
  AOF `everysec` on Redis).
* **Cassandra**: author names and video titles are denormalized copies (fast reads,
  may be stale after a rename – accepted trade-off).

## Team

Anir ALILLOUCH · Brahim EL HANAFI · Ismail BOUMAALIF · Ayman EN-NAKR ·
Nourddine LALI · Aymane LARHRISSI · Khadra HAMZA
