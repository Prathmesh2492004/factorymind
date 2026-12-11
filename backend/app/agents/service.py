"""Runs incident workflows: start, resume after human decisions, retry, auto-trigger.

LLM work is serialised through a semaphore: free-tier rate limits make parallel
investigations slower, not faster. Waiting for a human holds no slot.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import asyncpg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from ..anomaly.monitor import Monitor
from ..config import settings
from ..hub import hub
from ..knowledge.store import KnowledgeBase
from .graph import Deps, build_graph
from .llm import LLMNotConfigured, describe
from .trace import Tracer

log = logging.getLogger("agents.service")

OPEN_STATUSES = ("investigating", "awaiting_approval", "approved")
RECOVERY_GRACE = timedelta(minutes=3)
REJECT_COOLDOWN = timedelta(minutes=10)


class IncidentError(RuntimeError):
    pass


def serialize_incident(row: asyncpg.Record | dict) -> dict:
    out = dict(row)
    for k in ("diagnosis", "evaluation"):
        if isinstance(out.get(k), str):
            out[k] = json.loads(out[k])
    for k in ("created_at", "updated_at", "completed_at"):
        if out.get(k) is not None:
            out[k] = out[k].isoformat()
    return out


class IncidentService:
    def __init__(self, pool: asyncpg.Pool, kb: KnowledgeBase, monitor: Monitor, machines: dict[str, dict]) -> None:
        self.pool = pool
        self.kb = kb
        self.monitor = monitor
        self.machines = machines
        self.slot = asyncio.Semaphore(1)
        self.tasks: set[asyncio.Task] = set()
        self.active: set[int] = set()   # incidents with a run in progress (guards double clicks)
        self.graph = None
        self._cp_pool: AsyncConnectionPool | None = None
        self.queued = 0

    # ---------- lifecycle ----------
    async def setup(self) -> None:
        self._cp_pool = AsyncConnectionPool(
            settings.database_url, max_size=5, open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await self._cp_pool.open()
        saver = AsyncPostgresSaver(self._cp_pool)
        await saver.setup()
        deps = Deps(self.pool, self.kb, self.monitor, self.machines, self.set_status, self.evaluate)
        self.graph = build_graph(deps).compile(checkpointer=saver)

        # Incidents that were mid-run when the backend stopped continue from their last checkpoint.
        for row in await self.pool.fetch("SELECT id, thread_id FROM incidents WHERE status = 'investigating'"):
            log.info("resuming incident %s after restart", row["id"])
            self._spawn(row["id"], row["thread_id"], None)

    async def close(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self._cp_pool:
            await self._cp_pool.close()

    # ---------- status ----------
    async def set_status(self, incident_id: int, status: str, **fields) -> None:
        sets = ["status = $2", "updated_at = now()"]
        args: list = [incident_id, status]
        if status in ("completed", "rejected"):
            sets.append("completed_at = now()")
        for k, v in fields.items():
            args.append(v)
            sets.append(f"{k} = ${len(args)}")
        row = await self.pool.fetchrow(f"UPDATE incidents SET {', '.join(sets)} WHERE id = $1 RETURNING *", *args)
        await hub.broadcast({"type": "incident", "data": self._payload(row)})

    async def evaluate(self, incident_id: int, diagnosis: dict) -> None:
        """Score the diagnosis against the injected-fault ground truth. The agents never see this."""
        inc = await self.pool.fetchrow("SELECT machine_id, created_at FROM incidents WHERE id = $1", incident_id)
        truth = await self.pool.fetchval(
            "SELECT fault_type FROM fault_injections WHERE machine_id = $1 AND started_at <= $2 "
            "AND (cleared_at IS NULL OR cleared_at >= $2) ORDER BY started_at DESC LIMIT 1",
            inc["machine_id"], inc["created_at"])
        evaluation = {"expected": truth, "predicted": diagnosis["fault_type"],
                      "correct": truth is not None and truth == diagnosis["fault_type"]}
        await self.pool.execute("UPDATE incidents SET evaluation = $2::jsonb WHERE id = $1",
                                incident_id, json.dumps(evaluation))

    # ---------- commands ----------
    async def start(self, machine_id: str, trigger: str = "manual", anomaly_id: int | None = None) -> dict:
        if machine_id not in self.machines:
            raise IncidentError("unknown machine")
        if not describe()["configured"]:
            raise IncidentError("LLM not configured: set GROQ_API_KEY in .env (free key at console.groq.com)")
        open_id = await self.pool.fetchval(
            "SELECT id FROM incidents WHERE machine_id = $1 AND status = ANY($2::text[])", machine_id, list(OPEN_STATUSES))
        if open_id:
            raise IncidentError(f"incident FM-{open_id} is already open for {machine_id}")
        thread_id = str(uuid.uuid4())
        row = await self.pool.fetchrow(
            "INSERT INTO incidents (machine_id, status, trigger, trigger_anomaly_id, thread_id) "
            "VALUES ($1, 'investigating', $2, $3, $4) RETURNING *",
            machine_id, trigger, anomaly_id, thread_id)
        await hub.broadcast({"type": "incident", "data": self._payload(row)})
        await Tracer(self.pool, row["id"]).log("system", "info", "started", {"trigger": trigger, "anomaly_id": anomaly_id})
        self._spawn(row["id"], thread_id, {"incident_id": row["id"], "machine_id": machine_id})
        return self._payload(row)

    def _payload(self, row) -> dict:
        data = serialize_incident(row)
        machine = self.machines.get(row["machine_id"], {})
        return {**data, "machine_name": machine.get("name"), "machine_type": machine.get("type")}

    async def decide(self, incident_id: int, action: str, note: str, by: str) -> None:
        inc = await self._get(incident_id)
        if inc["status"] != "awaiting_approval":
            raise IncidentError(f"incident is {inc['status']}, not awaiting approval")
        if action == "revise" and not note.strip():
            raise IncidentError("say what should change when requesting a revision")
        self._spawn(incident_id, inc["thread_id"], Command(resume={"action": action, "note": note, "by": by}))

    async def complete(self, incident_id: int, notes: str, by: str) -> None:
        inc = await self._get(incident_id)
        if inc["status"] != "approved":
            raise IncidentError(f"incident is {inc['status']}, not approved")
        self._spawn(incident_id, inc["thread_id"], Command(resume={"notes": notes, "by": by}))

    async def retry(self, incident_id: int) -> None:
        inc = await self._get(incident_id)
        if inc["status"] != "failed":
            raise IncidentError("only failed incidents can be retried")
        await self.set_status(incident_id, "investigating", error=None)
        self._spawn(incident_id, inc["thread_id"], None)   # None = continue from the last checkpoint

    async def _get(self, incident_id: int) -> asyncpg.Record:
        inc = await self.pool.fetchrow("SELECT * FROM incidents WHERE id = $1", incident_id)
        if inc is None:
            raise IncidentError("unknown incident")
        return inc

    # ---------- running ----------
    def _spawn(self, incident_id: int, thread_id: str, graph_input) -> None:
        if incident_id in self.active:
            raise IncidentError("this incident is already being processed")
        self.active.add(incident_id)
        task = asyncio.create_task(self._run(incident_id, thread_id, graph_input))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _run(self, incident_id: int, thread_id: str, graph_input) -> None:
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 40}
        self.queued += 1
        acquired = False
        try:
            async with self.slot:
                self.queued -= 1
                acquired = True
                await self.graph.ainvoke(graph_input, config)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("incident %s failed", incident_id)
            msg = str(exc) if isinstance(exc, LLMNotConfigured) else f"{type(exc).__name__}: {exc}"
            await Tracer(self.pool, incident_id).log("system", "error", "failed", {"error": msg[:1000]})
            await self.set_status(incident_id, "failed", error=msg[:1000])
        finally:
            if not acquired:
                self.queued -= 1
            self.active.discard(incident_id)

    # ---------- auto-trigger ----------
    async def on_anomaly(self, event: str, anomaly: dict) -> None:
        if not settings.agents_auto_trigger or event == "resolved" or not describe()["configured"]:
            return
        started = datetime.fromisoformat(anomaly["started_at"])
        age = (datetime.now(timezone.utc) - started).total_seconds()
        if anomaly["severity"] != "critical" and age < settings.auto_trigger_after_seconds:
            return
        machine_id = anomaly["machine_id"]
        busy = await self.pool.fetchval(
            """
            SELECT 1 FROM incidents WHERE machine_id = $1 AND (
                status = ANY($2::text[])
                OR (status IN ('rejected', 'failed') AND updated_at > now() - $3::interval)
                -- just repaired: the anomaly lingers ~20 s and readings settle; don't open a duplicate
                OR (status = 'completed' AND (completed_at > now() - $4::interval OR completed_at >= $5)))
            LIMIT 1
            """,
            machine_id, list(OPEN_STATUSES), REJECT_COOLDOWN, RECOVERY_GRACE, started)
        if busy:
            return
        try:
            await self.start(machine_id, trigger="auto", anomaly_id=anomaly["id"])
            log.info("auto-started investigation on %s (anomaly %s)", machine_id, anomaly["id"])
        except IncidentError:
            pass  # raced with another trigger

    # ---------- reads ----------
    async def status(self) -> dict:
        row = await self.pool.fetchrow(
            "SELECT count(*) FILTER (WHERE evaluation IS NOT NULL AND evaluation->>'expected' IS NOT NULL) AS scored, "
            "count(*) FILTER (WHERE (evaluation->>'correct')::boolean) AS correct FROM incidents")
        return {"llm": describe(), "auto_trigger": settings.agents_auto_trigger,
                "running": self.slot.locked(), "queued": max(self.queued, 0),
                "accuracy": {"scored": row["scored"], "correct": row["correct"]}}
