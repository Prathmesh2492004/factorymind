"""FactoryMind as an MCP server: lets Claude Desktop (or any MCP client) read the plant.

Read-only tools over the REST API. Runs over stdio:

    docker exec -i factorymind-backend-1 python -m app.mcp_server

FACTORYMIND_API sets the API base URL (default http://localhost:8000).
"""

from __future__ import annotations

import os
from typing import Literal

import httpx
from mcp.server.fastmcp import FastMCP

API = os.getenv("FACTORYMIND_API", "http://localhost:8000").rstrip("/")

mcp = FastMCP("factorymind", instructions=(
    "FactoryMind monitors 6 simulated industrial machines (pumps, motors, a compressor, a fan). "
    "Use these tools to check machine status, anomalies, agent investigations (FM-ids), sensor history, "
    "spare parts and the maintenance knowledge base. All tools are read-only."))


async def _get(path: str, **params) -> object:
    async with httpx.AsyncClient(base_url=API, timeout=20) as client:
        r = await client.get(path, params={k: v for k, v in params.items() if v is not None})
        r.raise_for_status()
        return r.json()


def _fmt(v, nd: int = 1) -> str:
    return f"{v:.{nd}f}" if isinstance(v, (int, float)) else "n/a"


@mcp.tool()
async def plant_status() -> str:
    """Current status (normal / warning / critical / offline) and latest readings of every machine."""
    machines = await _get("/api/machines")
    lines = []
    for m in machines:
        r = m.get("latest") or {}
        lines.append(
            f"{m['id']} ({m['name']}, {m['type']}, {m['location']}): {m['status']}. "
            f"temperature {_fmt(r.get('temperature'))} °C, vibration {_fmt(r.get('vibration'), 2)} mm/s, "
            f"current {_fmt(r.get('current'))} A, speed {_fmt(r.get('rpm'), 0)} rpm")
    return "\n".join(lines)


@mcp.tool()
async def list_anomalies(status: Literal["open", "all"] = "open") -> str:
    """Anomalies found by the statistical monitor, with plain-English messages."""
    rows = await _get("/api/anomalies", status=status)
    if not rows:
        return "No anomalies." if status == "all" else "No open anomalies: every machine is within its normal range."
    return "\n".join(
        f"#{a['id']} {a['machine_id']} {a['metric']} [{a['severity']}] since {a['started_at'][:19]}"
        f"{'' if not a.get('resolved_at') else ' (resolved)'}: {a['message']}" for a in rows[:40])


@mcp.tool()
async def list_incidents() -> str:
    """Agent investigations: machine, status, diagnosis and work order title."""
    rows = await _get("/api/incidents")
    if not rows:
        return "No incidents yet."
    out = []
    for i in rows:
        d = i.get("diagnosis")
        diag = f"{d['fault_type']} ({round(d['confidence'] * 100)}%)" if d else "not diagnosed yet"
        out.append(f"FM-{i['id']} {i['machine_id']} {i['status']}: {diag}"
                   f"{' · ' + i['work_order_title'] if i.get('work_order_title') else ''} (opened {i['created_at'][:16]})")
    return "\n".join(out)


@mcp.tool()
async def get_incident(incident_id: int) -> str:
    """Full detail of one investigation: diagnosis with evidence, latest work order, and the report if written."""
    i = await _get(f"/api/incidents/{incident_id}")
    parts = [f"FM-{i['id']} on {i['machine_name']} ({i['machine_id']}): {i['status']}"]
    if d := i.get("diagnosis"):
        parts.append(f"Diagnosis: {d['fault_type']} ({round(d['confidence'] * 100)}%), urgency {d['urgency']}.\n"
                     f"{d['summary']}\nRoot cause: {d['root_cause']}\nEvidence:\n"
                     + "\n".join(f"- {e}" for e in d["evidence"]))
    if i.get("work_orders"):
        w = i["work_orders"][0]
        parts.append(f"Work order WO-{w['id']} rev {w['revision']} ({w['status']}): {w['title']}. "
                     f"Priority {w['priority']}, technician {w.get('technician_name') or 'unassigned'}, "
                     f"{w.get('estimated_hours')} h.\nSteps:\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(w["steps"], 1)))
    if i.get("report"):
        parts.append("Report:\n" + i["report"])
    if i.get("error"):
        parts.append(f"Error: {i['error']}")
    return "\n\n".join(parts)


@mcp.tool()
async def sensor_history(machine_id: str, minutes: int = 30) -> str:
    """Time-bucketed averages of all metrics for one machine over the last N minutes (max 1440)."""
    res = await _get(f"/api/machines/{machine_id}/readings", minutes=max(1, min(minutes, 1440)))
    rows = res["points"]
    if not rows:
        return "No readings in that window."
    step = max(1, len(rows) // 20)  # at most ~20 rows back to the model
    lines = [f"{machine_id}, last {minutes} min (time, temperature °C, vibration mm/s, current A, rpm):"]
    for r in rows[::step]:
        lines.append(f"{r['ts'][11:19]}  {_fmt(r.get('temperature'))}  {_fmt(r.get('vibration'), 2)}  "
                     f"{_fmt(r.get('current'))}  {_fmt(r.get('rpm'), 0)}")
    return "\n".join(lines)


@mcp.tool()
async def search_knowledge(query: str, machine_type: Literal["pump", "motor", "compressor", "fan", "any"] = "any") -> str:
    """Hybrid search over equipment manuals, troubleshooting guides and past incident reports."""
    res = await _get("/api/knowledge/search", q=query, k=4,
                     machine_type=None if machine_type == "any" else machine_type)
    results = res.get("results", [])
    if not results:
        return "No matching documents."
    return "\n\n".join(f"[{r['title']} > {r['heading']}]\n{r['content'][:900]}" for r in results)


@mcp.tool()
async def spare_parts(only_low: bool = True) -> str:
    """Spare-parts inventory with available quantity and store location."""
    rows = await _get("/api/inventory")
    out = []
    for p in rows:
        available = p["quantity"] - p["reserved"]
        if only_low and available > 1:
            continue
        out.append(f"{p['part_number']} \"{p['description']}\": {available} available, location {p['location']}")
    return "\n".join(out) or "No parts at 1 or fewer available."


if __name__ == "__main__":
    mcp.run()  # stdio
