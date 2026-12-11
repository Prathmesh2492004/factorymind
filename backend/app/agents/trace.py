"""Agent trace: every step is stored in agent_steps and pushed to dashboards live."""

from __future__ import annotations

import json
from typing import Any

import asyncpg

from ..hub import hub


def serialize_step(row: asyncpg.Record) -> dict:
    out = dict(row)
    if isinstance(out.get("content"), str):
        out["content"] = json.loads(out["content"])
    out["created_at"] = out["created_at"].isoformat()
    return out


class Tracer:
    def __init__(self, pool: asyncpg.Pool, incident_id: int) -> None:
        self.pool = pool
        self.incident_id = incident_id

    async def log(self, agent: str, kind: str, name: str | None, content: Any,
                  duration_ms: int | None = None, tokens: int | None = None) -> None:
        row = await self.pool.fetchrow(
            "INSERT INTO agent_steps (incident_id, agent, kind, name, content, duration_ms, tokens) "
            "VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7) RETURNING *",
            self.incident_id, agent, kind, name, json.dumps(content, default=str), duration_ms, tokens,
        )
        await hub.broadcast({"type": "agent_step", "data": serialize_step(row)})
