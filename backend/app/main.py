"""FastAPI entry point of the YouTube replica.

One process talks to the three databases:
    Vitess (MySQL 8.4)  -> core relational data, sharded videos   (app/vitess.py)
    Redis               -> cache, live counters, write-behind      (app/redis_layer.py)
    Cassandra           -> comments, replies, comment likes, history (app/cassandra_db.py)

The web UI (app/static/) is served on "/", the API on "/api/...".
Interactive API docs: /docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import redis_layer, state, vitess
from .cassandra_db import db as cassandra
from .config import settings
from .repository import VitessRepository
from .routers import channels, comments, lab, users, videos

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("waiting for Vitess ...")
    vitess.wait_until_ready()
    log.info("connecting to Cassandra ...")
    cassandra.connect()
    log.info("connecting to Redis ...")
    state.redis_client = redis_layer.make_client(settings.redis_url)
    state.redis_client.ping()
    state.repo = VitessRepository()
    state.video_redis = redis_layer.VideoRedis(state.redis_client, state.repo)
    state.flusher = redis_layer.CounterFlusher(state.video_redis,
                                               interval=settings.flush_interval_seconds)
    state.flusher.start()
    log.info("all databases connected")
    yield
    state.flusher.stop()          # final flush of the Redis counters
    cassandra.close()


app = FastAPI(title="YouTube Replica - Data Layer Demo", version="2.0.0",
              lifespan=lifespan)

for router in (users.router, channels.router, videos.router,
               comments.router, lab.router):
    app.include_router(router, prefix="/api")

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_ui(request, call_next):
    """Browsers must re-check the UI files on every load (cheap 304 if unchanged),
    otherwise an old cached style.css/app.js is mixed with a new index.html."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")
