"""Database pool + a tiny SQL migration runner.

Migrations live in app/migrations/NNN_name.sql and are applied once, in order,
inside a transaction. Applied versions are tracked in schema_migrations.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import asyncpg
from pgvector.asyncpg import register_vector

from .config import settings

log = logging.getLogger("db")
MIGRATIONS_DIR = Path(__file__).parent / "migrations"


async def _init_connection(conn: asyncpg.Connection) -> None:
    await register_vector(conn)


async def connect() -> asyncpg.Pool:
    for attempt in range(30):
        try:
            # Migrations first, on a plain connection: the vector type may not exist yet.
            conn = await asyncpg.connect(settings.database_url)
            try:
                await migrate(conn)
            finally:
                await conn.close()
            return await asyncpg.create_pool(
                settings.database_url, min_size=1, max_size=10, init=_init_connection
            )
        except (OSError, asyncpg.CannotConnectNowError) as exc:
            log.warning("database not ready (%s), retry %d", exc, attempt + 1)
            await asyncio.sleep(2)
    raise RuntimeError("could not connect to database")


async def migrate(conn: asyncpg.Connection) -> None:
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    applied = {r["version"] for r in await conn.fetch("SELECT version FROM schema_migrations")}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = path.stem
        if version in applied:
            continue
        log.info("applying migration %s", version)
        async with conn.transaction():
            await conn.execute(path.read_text(encoding="utf-8"))
            await conn.execute("INSERT INTO schema_migrations (version) VALUES ($1)", version)
