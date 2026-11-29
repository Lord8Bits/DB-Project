"""All settings of the backend, read from environment variables (or .env).

Defaults work when the app runs on the host and the databases run in Docker
(ports published on localhost). Inside docker-compose the host names are
overridden (vitess / redis / cassandra).
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent.parent      # repository root


class Settings(BaseSettings):
    # --- Vitess (VTGate speaks the MySQL protocol) ---
    vitess_host: str = "127.0.0.1"
    vitess_port: int = 15003
    vitess_user: str = "root"
    vitess_password: str = ""

    # --- Redis ---
    redis_url: str = "redis://127.0.0.1:6379/0"
    flush_interval_seconds: float = 5.0

    # --- Cassandra ---
    cassandra_hosts: str = "127.0.0.1"
    cassandra_port: int = 9042
    cassandra_keyspace: str = "youtube_nosql"
    comment_shards: int = 4
    like_shards: int = 16

    # --- paths ---
    cassandra_schema_file: Path = ROOT / "db" / "cassandra" / "schema.cql"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cassandra_contact_points(self) -> list[str]:
        return [h.strip() for h in self.cassandra_hosts.split(",") if h.strip()]


settings = Settings()
