"""Tools the agents can call. Each returns compact text: the model reads it, and
free-tier token budgets are small."""

from __future__ import annotations

from typing import Literal

import asyncpg
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from ..knowledge.store import KnowledgeBase

MAX_CHUNK_CHARS = 700


class SearchArgs(BaseModel):
    query: str = Field(description="Symptoms or topic, e.g. 'vibration rising with impact spikes'")
    machine_type: Literal["pump", "motor", "compressor", "fan", "any"] = Field(
        "any", description="Limit to one machine type (general guides are always included)")


class TrendArgs(BaseModel):
    metric: Literal["temperature", "vibration", "current", "rpm"]
    minutes: int = Field(15, ge=2, le=120, description="How far back to look")


class PartsArgs(BaseModel):
    part_numbers: list[str] = Field(min_length=1, max_length=10, description="e.g. ['FM-B-6309']")


class TechArgs(BaseModel):
    skill: Literal["mechanical", "electrical", "instrumentation", "alignment", "vibration"]


def build_tools(pool: asyncpg.Pool, kb: KnowledgeBase, machine_id: str) -> dict[str, StructuredTool]:
    async def search_knowledge(query: str, machine_type: str = "any") -> str:
        res = await kb.search(query, machine_type=None if machine_type == "any" else machine_type, k=4)
        if not res["results"]:
            return f"No results (knowledge base state: {res['state']})."
        out = []
        for r in res["results"]:
            content = r["content"]
            if len(content) > MAX_CHUNK_CHARS:
                content = content[:MAX_CHUNK_CHARS] + " …"
            out.append(f"[{r['title']} > {r['heading']}]\n{content}")
        return "\n\n".join(out)

    async def get_sensor_trend(metric: str, minutes: int = 15) -> str:
        bucket = max(30, minutes * 60 // 15)  # ~15 rows
        rows = await pool.fetch(
            f"""
            SELECT date_bin(make_interval(secs => $3), time, TIMESTAMPTZ 'epoch') AS b,
                   avg({metric}) AS avg, max({metric}) AS max, count(*) - count({metric}) AS missing
            FROM sensor_readings
            WHERE machine_id = $1 AND time > now() - make_interval(mins => $2)
            GROUP BY b ORDER BY b
            """,
            machine_id, minutes, float(bucket),
        )
        if not rows:
            return "No data."
        lines = [f"{metric} on {machine_id}, {bucket}s buckets (avg / max / missing readings):"]
        for r in rows:
            avg = "n/a" if r["avg"] is None else f"{r['avg']:.3f}"
            mx = "n/a" if r["max"] is None else f"{r['max']:.3f}"
            lines.append(f"{r['b'].strftime('%H:%M:%S')}  {avg} / {mx} / {r['missing']}")
        return "\n".join(lines)

    async def check_parts(part_numbers: list[str]) -> str:
        rows = await pool.fetch(
            "SELECT part_number, description, quantity - reserved AS available, location "
            "FROM parts_inventory WHERE part_number = ANY($1::text[])",
            [p.strip().upper() for p in part_numbers],
        )
        found = {r["part_number"]: r for r in rows}
        lines = []
        for p in part_numbers:
            r = found.get(p.strip().upper())
            if r is None:
                lines.append(f"{p}: NOT a known part number")
            else:
                stock = f"{r['available']} available" if r["available"] > 0 else "OUT OF STOCK"
                lines.append(f"{r['part_number']} \"{r['description']}\": {stock}, location {r['location']}")
        return "\n".join(lines)

    async def find_technicians(skill: str) -> str:
        rows = await pool.fetch(
            """
            SELECT t.id, t.name, t.skills, t.shift, t.on_shift,
                   (SELECT count(*) FROM work_orders w WHERE w.technician_id = t.id AND w.status = 'approved') AS open_jobs
            FROM technicians t WHERE $1 = ANY(t.skills) ORDER BY t.on_shift DESC, open_jobs, t.id
            """,
            skill,
        )
        if not rows:
            return f"No technicians with skill '{skill}'."
        return "\n".join(
            f"id {r['id']}: {r['name']} ({', '.join(r['skills'])}), {r['shift']} shift, "
            f"{'on shift' if r['on_shift'] else 'off shift'}, {r['open_jobs']} open jobs"
            for r in rows
        )

    return {
        "search_knowledge": StructuredTool.from_function(
            coroutine=search_knowledge, name="search_knowledge", args_schema=SearchArgs,
            description="Search equipment manuals, troubleshooting guides and past incident reports."),
        "get_sensor_trend": StructuredTool.from_function(
            coroutine=get_sensor_trend, name="get_sensor_trend", args_schema=TrendArgs,
            description="Recent history of one metric for this machine, in time buckets."),
        "check_parts": StructuredTool.from_function(
            coroutine=check_parts, name="check_parts", args_schema=PartsArgs,
            description="Check stock and location of spare parts by part number."),
        "find_technicians": StructuredTool.from_function(
            coroutine=find_technicians, name="find_technicians", args_schema=TechArgs,
            description="List technicians with a skill, their shift and current workload."),
    }
