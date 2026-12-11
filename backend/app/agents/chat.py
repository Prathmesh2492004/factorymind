"""Plant assistant: answers questions about the plant by calling read-only tools over live
data, history, incidents, inventory and the knowledge base. It never changes anything."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Literal

import asyncpg
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from ..knowledge.store import KnowledgeBase
from .tools import build_tools

MAX_ROUNDS = 6
MAX_RESULT_CHARS = 3000
Metric = Literal["temperature", "vibration", "current", "rpm"]

SYSTEM = """You are FactoryMind's plant assistant for maintenance staff. Answer questions about the
machines using your tools; never guess numbers. Current time: {now} UTC.
Machines: {machines}.
Rules:
- Call tools to get facts, then answer briefly and concretely, with numbers and units.
- Refer to incidents as FM-<id> and work orders as WO-<id>.
- If the data doesn't answer the question, say so. You can't change anything (no faults, approvals or orders).
- Use short Markdown: a sentence or two, then bullets if listing several items."""


class MachineArg(BaseModel):
    machine_id: str = Field(description="Machine id, e.g. 'pump-1'")


class AnomalyArgs(BaseModel):
    machine_id: str = Field("any", description="Machine id or 'any'")
    hours: int = Field(24, ge=1, le=168, description="How far back")
    only_open: bool = Field(False, description="Only anomalies still open")


class IncidentArgs(BaseModel):
    machine_id: str = Field("any", description="Machine id or 'any'")
    limit: int = Field(10, ge=1, le=30)


class StatsArgs(BaseModel):
    machine_id: str
    metric: Metric
    minutes: int = Field(60, ge=5, le=7 * 24 * 60, description="Window to summarise")


class NoArgs(BaseModel):
    pass


def build_chat_tools(pool: asyncpg.Pool, kb: KnowledgeBase, machines: dict[str, dict],
                     status_of, latest: dict[str, dict]) -> list[StructuredTool]:
    def bad_machine(machine_id: str) -> str | None:
        if machine_id != "any" and machine_id not in machines:
            return f"Unknown machine '{machine_id}'. Known: {', '.join(machines)}"
        return None

    async def plant_status() -> str:
        open_rows = await pool.fetch(
            "SELECT machine_id, severity, message FROM anomalies WHERE resolved_at IS NULL ORDER BY started_at")
        by_machine: dict[str, list[str]] = {}
        for r in open_rows:
            by_machine.setdefault(r["machine_id"], []).append(f"[{r['severity']}] {r['message']}")
        lines = []
        for mid, m in machines.items():
            r = latest.get(mid) or {}
            vals = ", ".join(f"{k} {r[k]:.1f}" for k in ("temperature", "vibration", "current", "rpm")
                             if isinstance(r.get(k), (int, float)))
            lines.append(f"{mid} ({m['name']}, {m['type']}, {m['location']}): {status_of(mid)}; {vals or 'no data'}")
            lines += [f"   anomaly: {a}" for a in by_machine.get(mid, [])]
        return "\n".join(lines)

    async def list_anomalies(machine_id: str = "any", hours: int = 24, only_open: bool = False) -> str:
        if err := bad_machine(machine_id):
            return err
        rows = await pool.fetch(
            """
            SELECT id, machine_id, metric, kind, severity, message, started_at, resolved_at
            FROM anomalies
            WHERE started_at > now() - make_interval(hours => $1)
              AND ($2 = 'any' OR machine_id = $2) AND (NOT $3 OR resolved_at IS NULL)
            ORDER BY started_at DESC LIMIT 40
            """, hours, machine_id, only_open)
        if not rows:
            return "No anomalies in that window."
        return "\n".join(
            f"#{r['id']} {r['machine_id']} {r['metric']} {r['kind']} [{r['severity']}] "
            f"{r['started_at']:%m-%d %H:%M} -> {'open' if r['resolved_at'] is None else f'{r['resolved_at']:%H:%M}'}: "
            f"{r['message']}" for r in rows)

    async def list_incidents(machine_id: str = "any", limit: int = 10) -> str:
        if err := bad_machine(machine_id):
            return err
        rows = await pool.fetch(
            """
            SELECT i.id, i.machine_id, i.status, i.diagnosis, i.created_at, i.completed_at, i.report,
                   w.id AS wo_id, w.title, w.status AS wo_status, w.estimated_hours, t.name AS technician
            FROM incidents i
            LEFT JOIN LATERAL (SELECT * FROM work_orders w WHERE w.incident_id = i.id
                               ORDER BY revision DESC LIMIT 1) w ON true
            LEFT JOIN technicians t ON t.id = w.technician_id
            WHERE $1 = 'any' OR i.machine_id = $1
            ORDER BY i.created_at DESC LIMIT $2
            """, machine_id, limit)
        if not rows:
            return "No incidents."
        out = []
        for r in rows:
            d = r["diagnosis"]
            d = json.loads(d) if isinstance(d, str) else d
            diag = f"{d['fault_type']} ({d['confidence']:.0%}): {d['summary']}" if d else "not diagnosed"
            wo = (f"WO-{r['wo_id']} '{r['title']}' {r['wo_status']}, {r['technician'] or 'unassigned'}, "
                  f"{r['estimated_hours']} h" if r["wo_id"] else "no work order")
            out.append(f"FM-{r['id']} {r['machine_id']} {r['status']} opened {r['created_at']:%m-%d %H:%M}"
                       f"{f', closed {r['completed_at']:%m-%d %H:%M}' if r['completed_at'] else ''}\n"
                       f"   diagnosis: {diag}\n   {wo}")
        return "\n".join(out)

    async def sensor_stats(machine_id: str, metric: str, minutes: int = 60) -> str:
        if err := bad_machine(machine_id):
            return err
        r = await pool.fetchrow(
            f"""
            SELECT min({metric}) AS min, avg({metric}) AS avg, max({metric}) AS max,
                   count(*) AS n, count(*) - count({metric}) AS missing
            FROM sensor_readings WHERE machine_id = $1 AND time > now() - make_interval(mins => $2)
            """, machine_id, minutes)  # metric is a Literal, safe to interpolate
        if not r["n"]:
            return "No readings in that window."
        bucket = max(60, minutes * 60 // 8)
        rows = await pool.fetch(
            f"""
            SELECT date_bin(make_interval(secs => $3), time, TIMESTAMPTZ 'epoch') AS b, avg({metric}) AS avg
            FROM sensor_readings WHERE machine_id = $1 AND time > now() - make_interval(mins => $2)
            GROUP BY b ORDER BY b
            """, machine_id, minutes, float(bucket))
        trend = ", ".join(f"{x['b']:%H:%M} {x['avg']:.2f}" for x in rows if x["avg"] is not None)
        return (f"{metric} on {machine_id}, last {minutes} min: min {r['min']:.2f}, avg {r['avg']:.2f}, "
                f"max {r['max']:.2f} ({r['n']} readings, {r['missing']} missing).\nAverages: {trend}")

    async def low_stock_parts() -> str:
        rows = await pool.fetch(
            "SELECT part_number, description, quantity, reserved, location FROM parts_inventory "
            "WHERE quantity - reserved <= 1 ORDER BY quantity - reserved, part_number")
        if not rows:
            return "No parts at 1 or fewer available."
        return "\n".join(f"- {r['part_number']} \"{r['description']}\": {r['quantity'] - r['reserved']} available, "
                         f"{r['reserved']} reserved, location {r['location']}" for r in rows)

    shared = build_tools(pool, kb, machine_id="")
    return [
        StructuredTool.from_function(coroutine=plant_status, name="plant_status", args_schema=NoArgs,
                                     description="Current status and latest readings of every machine, with open anomalies."),
        StructuredTool.from_function(coroutine=list_anomalies, name="list_anomalies", args_schema=AnomalyArgs,
                                     description="Anomalies detected in a time window, newest first."),
        StructuredTool.from_function(coroutine=list_incidents, name="list_incidents", args_schema=IncidentArgs,
                                     description="Agent investigations (FM-ids) with diagnosis and work order."),
        StructuredTool.from_function(coroutine=sensor_stats, name="sensor_stats", args_schema=StatsArgs,
                                     description="Min / avg / max and a coarse trend of one metric for one machine."),
        StructuredTool.from_function(coroutine=low_stock_parts, name="low_stock_parts", args_schema=NoArgs,
                                     description="Spare parts with 1 or fewer available."),
        shared["search_knowledge"],
        shared["check_parts"],
    ]


def _preview(text: str, n: int = 400) -> str:
    return text if len(text) <= n else text[:n] + " …"


async def answer(llm: BaseChatModel, tools: list[StructuredTool], machines: dict[str, dict],
                 question: str, history: list[dict]) -> dict:
    """Run the tool loop. Returns {answer, tools: [{name, args, result, ms}], tokens, duration_ms}."""
    started = time.monotonic()
    by_name = {t.name: t for t in tools}
    machine_list = ", ".join(f"{mid} ({m['name']}, {m['type']})" for mid, m in machines.items())
    messages: list = [SystemMessage(SYSTEM.format(now=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                                  machines=machine_list))]
    for turn in history[-6:]:
        messages.append(HumanMessage(turn["question"][:2000]))
        messages.append(AIMessage(turn["answer"][:2000]))
    messages.append(HumanMessage(question))

    calls: list[dict] = []
    tokens = 0
    bound = llm.bind_tools(tools)
    for _ in range(MAX_ROUNDS):
        ai: AIMessage = await bound.ainvoke(messages)
        tokens += (ai.usage_metadata or {}).get("total_tokens", 0)
        messages.append(ai)
        if not ai.tool_calls:
            return {"answer": str(ai.content).strip(), "tools": calls, "tokens": tokens,
                    "duration_ms": int((time.monotonic() - started) * 1000)}
        for call in ai.tool_calls:
            t0 = time.monotonic()
            tool = by_name.get(call["name"])
            try:
                result = (await tool.ainvoke(call["args"])) if tool else f"Unknown tool {call['name']}"
            except Exception as exc:  # bad arguments: tell the model
                result = f"Tool error: {exc}"
            result = str(result)[:MAX_RESULT_CHARS]
            calls.append({"name": call["name"], "args": call["args"], "result": _preview(result),
                          "ms": int((time.monotonic() - t0) * 1000)})
            messages.append(ToolMessage(result, tool_call_id=call["id"]))

    # Out of rounds: answer with what was gathered.
    messages.append(HumanMessage("Answer the question now with the information you have."))
    ai = await llm.ainvoke(messages)
    tokens += (ai.usage_metadata or {}).get("total_tokens", 0)
    return {"answer": str(ai.content).strip(), "tools": calls, "tokens": tokens,
            "duration_ms": int((time.monotonic() - started) * 1000)}
