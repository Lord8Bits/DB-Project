"""Connections to VTGate (Vitess) through the normal MySQL protocol.

`get_conn()` hands out a pymysql connection from a tiny pool. Use it as:

    with vitess.conn() as c, c.cursor() as cur:
        cur.execute("SELECT ...")

For a real multi-statement transaction:

    with vitess.transaction() as cur:
        cur.execute("INSERT ...")
        cur.execute("UPDATE ...")      # COMMIT at the end, ROLLBACK on error
"""
from __future__ import annotations

import queue
import time
from contextlib import contextmanager

import pymysql
import pymysql.cursors

from .config import settings

_POOL_SIZE = 10
_pool: "queue.LifoQueue[pymysql.connections.Connection]" = queue.LifoQueue(_POOL_SIZE)


def _new_connection() -> pymysql.connections.Connection:
    return pymysql.connect(
        host=settings.vitess_host,
        port=settings.vitess_port,
        user=settings.vitess_user,
        password=settings.vitess_password,
        charset="utf8mb4",
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
    )


def wait_until_ready(timeout: float = 180) -> None:
    """Block until VTGate answers and both keyspaces have their tables."""
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            c = _new_connection()
            with c.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM yt_core.users")
                cur.execute("SELECT COUNT(*) AS n FROM yt_videos.videos")
            c.close()
            return
        except Exception as exc:  # noqa: BLE001 - we retry on anything
            last = exc
            time.sleep(3)
    raise RuntimeError(f"Vitess not ready after {timeout}s: {last}")


@contextmanager
def conn():
    try:
        c = _pool.get_nowait()
        c.ping(reconnect=True)
    except queue.Empty:
        c = _new_connection()
    try:
        yield c
    except Exception:
        # The connection may be in a bad state (open transaction, broken
        # socket): do not give it back to the pool.
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass
        raise
    else:
        try:
            _pool.put_nowait(c)
        except queue.Full:
            c.close()


@contextmanager
def transaction():
    """BEGIN ... COMMIT; ROLLBACK if anything inside raises."""
    with conn() as c:
        c.begin()
        try:
            with c.cursor() as cur:
                yield cur
            c.commit()
        except Exception:
            c.rollback()
            raise


def query(sql: str, params=None) -> list[dict]:
    with conn() as c, c.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def query_one(sql: str, params=None) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params=None) -> int:
    with conn() as c, c.cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount
