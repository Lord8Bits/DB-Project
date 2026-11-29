"""Cassandra connection + schema bootstrap.

Originally casandra_module/app/database.py (Ayman). Changes:
  * the CQL schema moved to db/cassandra/schema.cql (one source of truth);
  * prepared statements are cached (`prepare`) instead of re-parsing every query.
"""
from __future__ import annotations

import logging
import time

from cassandra.cluster import Cluster
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy
from cassandra.query import dict_factory

from .config import settings

log = logging.getLogger("cassandra_db")


def load_schema_statements() -> list[str]:
    text = settings.cassandra_schema_file.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


class CassandraDB:
    def __init__(self):
        self.cluster = None
        self.session = None
        self._prepared: dict[str, object] = {}

    def connect(self, attempts: int = 60, delay: float = 5.0) -> None:
        last = None
        for _ in range(attempts):
            try:
                self.cluster = Cluster(
                    contact_points=settings.cassandra_contact_points,
                    port=settings.cassandra_port,
                    protocol_version=5,                 # Cassandra 5 native protocol
                    load_balancing_policy=TokenAwarePolicy(
                        DCAwareRoundRobinPolicy(local_dc="datacenter1")))
                self.session = self.cluster.connect()
                for statement in load_schema_statements():
                    self.session.execute(statement)
                self.session.set_keyspace(settings.cassandra_keyspace)
                self.session.row_factory = dict_factory
                log.info("connected to Cassandra")
                return
            except Exception as exc:  # noqa: BLE001
                last = exc
                if self.cluster:
                    self.cluster.shutdown()
                    self.cluster = None
                time.sleep(delay)
        raise RuntimeError(f"Cassandra connection failed: {last}")

    def prepare(self, cql: str):
        stmt = self._prepared.get(cql)
        if stmt is None:
            stmt = self.session.prepare(cql)
            self._prepared[cql] = stmt
        return stmt

    def execute(self, cql: str, params=()):
        """Run a statement. Parametrised statements are prepared once."""
        if self.session is None:
            raise RuntimeError("Cassandra is not connected")
        if params:
            return self.session.execute(self.prepare(cql), params)
        return self.session.execute(cql)

    def close(self) -> None:
        if self.session:
            self.session.shutdown()
        if self.cluster:
            self.cluster.shutdown()


db = CassandraDB()
