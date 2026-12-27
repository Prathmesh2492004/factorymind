from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import db
from .auth import User, authenticate, current_user, ensure_demo_users, make_token, require
from .agents import chat as chat_agent
from .agents.llm import LLMNotConfigured, get_llm
from .agents.service import IncidentError, IncidentService, serialize_incident
from .agents.trace import serialize_step
from .anomaly.monitor import Monitor, serialize
from .config import settings
from .hub import hub
from .ingest import Ingestor
from .knowledge.store import KnowledgeBase

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for noisy in ("httpx", "huggingface_hub"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("api")

FAULT_TYPES = {
    "bearing_wear": "Bearing wear: rising vibration with impact spikes, slow temperature rise",
    "overheating": "Cooling failure: temperature climbs steadily, slight current increase",
    "electrical_fault": "Electrical fault: current surges and becomes noisy, RPM drops",
    "misalignment": "Shaft misalignment: oscillating vibration, small current increase",
    "sensor_failure": "Sensor failure: temperature probe drops out and freezes at a stale value",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await db.connect()
    await ensure_demo_users(pool)
    ingestor = Ingestor(pool)
    await ingestor.load_machines()
    monitor = Monitor(pool, ingestor.machines)
    ingestor.on_reading = monitor.add
    ingestor.on_restart = monitor.note_restart
    kb = KnowledgeBase(pool)
    app.state.pool = pool
    app.state.ingestor = ingestor
    app.state.kb = kb
    app.state.monitor = monitor
    incidents = IncidentService(pool, kb, monitor, ingestor.machines)
    await incidents.setup()
    monitor.on_event = incidents.on_anomaly
    app.state.incidents = incidents
    tasks = [
        asyncio.create_task(ingestor.run_embedded() if settings.simulator_mode == "embedded" else ingestor.run()),
        asyncio.create_task(ingestor.flush_forever()),
        asyncio.create_task(ingestor.prune_forever()),
        asyncio.create_task(monitor.run()),
        asyncio.create_task(kb.sync_folder_in_background()),
    ]
    yield
    for t in tasks:
        t.cancel()
    await incidents.close()
    await pool.close()


app = FastAPI(title="FactoryMind API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _ingestor() -> Ingestor:
    return app.state.ingestor


# ---------- health ----------
@app.get("/api/health")
async def health():
    ing = _ingestor()
    mon: Monitor = app.state.monitor
    return {"status": "ok", "mqtt_connected": ing.mqtt_connected,
            "readings_ingested": ing.readings_ingested, "live_clients": len(hub.clients),
            "monitor": {"baselines": len(mon.baselines), "expected": len(ing.machines) * 4,
                        "open_anomalies": len(mon.open)},
            "knowledge": {"state": app.state.kb.state}}


# ---------- auth ----------
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/auth/login")
async def login(req: LoginRequest):
    user = await authenticate(app.state.pool, req.username, req.password)
    if user is None:
        raise HTTPException(401, "Wrong username or password")
    return {"token": make_token(user), "user": user.public()}


@app.get("/api/auth/me")
async def me(user: User = Depends(current_user)):
    return user.public()


# ---------- machines ----------
@app.get("/api/machines")
async def list_machines():
    ing = _ingestor()
    return [
        {**machine, "status": ing.status_of(mid), "latest": ing.latest.get(mid)}
        for mid, machine in ing.machines.items()
    ]


@app.get("/api/machines/{machine_id}/readings")
async def machine_readings(machine_id: str, minutes: int = Query(15, ge=1, le=7 * 24 * 60)):
    if machine_id not in _ingestor().machines:
        raise HTTPException(404, "unknown machine")
    # Aim for ~600 points whatever the window (date_bin works with or without TimescaleDB).
    bucket_seconds = max(1, (minutes * 60) // 600)
    rows = await app.state.pool.fetch(
        """
        SELECT date_bin(make_interval(secs => $3), time, TIMESTAMPTZ 'epoch') AS ts,
               round(avg(temperature)::numeric, 2)::float AS temperature,
               round(avg(vibration)::numeric, 3)::float AS vibration,
               round(avg(current)::numeric, 2)::float AS current,
               round(avg(rpm)::numeric, 1)::float AS rpm
        FROM sensor_readings
        WHERE machine_id = $1 AND time > now() - make_interval(mins => $2)
        GROUP BY ts ORDER BY ts
        """,
        machine_id, minutes, float(bucket_seconds),
    )
    return {"machine_id": machine_id, "bucket_seconds": bucket_seconds,
            "points": [{k: (v.isoformat() if k == "ts" else v) for k, v in dict(r).items()} for r in rows]}


# ---------- fault injection (demo control panel) ----------
class FaultRequest(BaseModel):
    machine_id: str
    fault_type: Literal["bearing_wear", "overheating", "electrical_fault", "misalignment", "sensor_failure"]
    ramp_seconds: int = Field(120, ge=0, le=3600)


@app.get("/api/faults/types")
async def fault_types():
    return [{"id": k, "description": v} for k, v in FAULT_TYPES.items()]


@app.get("/api/faults")
async def active_faults():
    rows = await app.state.pool.fetch(
        "SELECT id, machine_id, fault_type, ramp_seconds, started_at FROM fault_injections "
        "WHERE cleared_at IS NULL ORDER BY started_at"
    )
    return [dict(r) for r in rows]


@app.post("/api/faults", status_code=201)
async def inject_fault(req: FaultRequest, user: User = Depends(require("operator", "supervisor"))):
    ing = _ingestor()
    if req.machine_id not in ing.machines:
        raise HTTPException(404, "unknown machine")
    try:
        await ing.publish("factory/control/inject", req.model_dump())
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    async with app.state.pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "UPDATE fault_injections SET cleared_at = now() WHERE machine_id = $1 AND cleared_at IS NULL",
            req.machine_id,
        )
        row = await conn.fetchrow(
            "INSERT INTO fault_injections (machine_id, fault_type, ramp_seconds) VALUES ($1, $2, $3) "
            "RETURNING id, machine_id, fault_type, ramp_seconds, started_at",
            req.machine_id, req.fault_type, req.ramp_seconds,
        )
    await hub.broadcast({"type": "faults_changed"})
    return dict(row)


@app.delete("/api/faults/{machine_id}")
async def clear_fault(machine_id: str, user: User = Depends(require("operator", "supervisor", "technician"))):
    return await _clear_fault(machine_id)


async def _clear_fault(machine_id: str) -> dict:
    ing = _ingestor()
    if machine_id not in ing.machines:
        raise HTTPException(404, "unknown machine")
    try:
        await ing.publish("factory/control/clear", {"machine_id": machine_id})
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    await app.state.pool.execute(
        "UPDATE fault_injections SET cleared_at = now() WHERE machine_id = $1 AND cleared_at IS NULL", machine_id
    )
    await hub.broadcast({"type": "faults_changed"})
    return {"cleared": machine_id}


# ---------- anomalies ----------
@app.get("/api/anomalies")
async def list_anomalies(
    status: Literal["open", "all"] = "open",
    machine_id: str | None = None,
    limit: int = Query(50, ge=1, le=500),
):
    rows = await app.state.pool.fetch(
        """
        SELECT * FROM anomalies
        WHERE ($1 = 'all' OR resolved_at IS NULL) AND ($2::text IS NULL OR machine_id = $2)
        ORDER BY (resolved_at IS NULL) DESC, started_at DESC
        LIMIT $3
        """,
        status, machine_id, limit,
    )
    return [serialize(r) for r in rows]


# ---------- knowledge base (RAG retrieval) ----------
@app.get("/api/knowledge/documents")
async def list_documents():
    return await app.state.kb.list_documents()


@app.get("/api/knowledge/search")
async def search_knowledge(
    q: str = Query(..., min_length=2, max_length=500),
    machine_type: str | None = None,
    k: int = Query(5, ge=1, le=20),
):
    return await app.state.kb.search(q, machine_type=machine_type, k=k)


@app.post("/api/knowledge/reindex")
async def reindex_knowledge(user: User = Depends(require("admin"))):
    return await app.state.kb.sync_folder()


# ---------- agents: incidents and work orders ----------
class StartIncident(BaseModel):
    machine_id: str


class DecisionRequest(BaseModel):
    action: Literal["approve", "revise", "reject"]
    note: str = Field("", max_length=1000)


class CompletionRequest(BaseModel):
    notes: str = Field("", max_length=2000)


def _incident_error(exc: IncidentError) -> HTTPException:
    msg = str(exc)
    return HTTPException(404 if msg.startswith("unknown") else 409, msg)


@app.get("/api/agents/status")
async def agents_status():
    return await app.state.incidents.status()


@app.get("/api/incidents")
async def list_incidents(limit: int = Query(50, ge=1, le=200)):
    rows = await app.state.pool.fetch(
        """
        SELECT i.id, i.machine_id, i.status, i.trigger, i.diagnosis, i.evaluation, i.error,
               i.created_at, i.updated_at, i.completed_at, m.name AS machine_name,
               (SELECT w.title FROM work_orders w WHERE w.incident_id = i.id ORDER BY w.revision DESC LIMIT 1) AS work_order_title
        FROM incidents i JOIN machines m ON m.id = i.machine_id
        ORDER BY (i.status IN ('awaiting_approval', 'investigating', 'approved')) DESC, i.created_at DESC
        LIMIT $1
        """,
        limit,
    )
    return [serialize_incident(r) for r in rows]


@app.get("/api/incidents/{incident_id}")
async def get_incident(incident_id: int):
    pool = app.state.pool
    inc = await pool.fetchrow(
        "SELECT i.*, m.name AS machine_name, m.type AS machine_type FROM incidents i "
        "JOIN machines m ON m.id = i.machine_id WHERE i.id = $1", incident_id)
    if inc is None:
        raise HTTPException(404, "unknown incident")
    work_orders = await pool.fetch(
        "SELECT w.*, t.name AS technician_name FROM work_orders w LEFT JOIN technicians t ON t.id = w.technician_id "
        "WHERE w.incident_id = $1 ORDER BY w.revision DESC", incident_id)
    steps = await pool.fetch("SELECT * FROM agent_steps WHERE incident_id = $1 ORDER BY id", incident_id)
    parts = {r["part_number"]: dict(r) for r in await pool.fetch(
        "SELECT part_number, description, quantity - reserved AS available, location FROM parts_inventory")}

    def wo_out(r):
        d = dict(r)
        for k in ("steps", "parts"):
            if isinstance(d[k], str):
                d[k] = json.loads(d[k])
        for p in d["parts"]:
            p.update({k: v for k, v in parts.get(p["part_number"], {}).items() if k != "part_number"})
        for k in ("created_at", "decided_at", "completed_at"):
            if d.get(k) is not None:
                d[k] = d[k].isoformat()
        return d

    return {**serialize_incident(inc), "work_orders": [wo_out(w) for w in work_orders],
            "steps": [serialize_step(s) for s in steps]}


@app.post("/api/incidents", status_code=201)
async def start_incident(req: StartIncident, user: User = Depends(require("operator", "supervisor"))):
    try:
        return await app.state.incidents.start(req.machine_id, trigger="manual")
    except IncidentError as exc:
        raise _incident_error(exc)


@app.post("/api/incidents/{incident_id}/decision", status_code=202)
async def decide_incident(incident_id: int, req: DecisionRequest, user: User = Depends(require("supervisor"))):
    try:
        await app.state.incidents.decide(incident_id, req.action, req.note, user.name)
    except IncidentError as exc:
        raise _incident_error(exc)
    return {"accepted": req.action}


@app.post("/api/incidents/{incident_id}/complete", status_code=202)
async def complete_incident(incident_id: int, req: CompletionRequest, user: User = Depends(require("technician", "supervisor"))):
    """The technician reports the job done. In the demo this also repairs the simulated machine."""
    svc: IncidentService = app.state.incidents
    try:
        await svc.complete(incident_id, req.notes, user.name)
    except IncidentError as exc:
        raise _incident_error(exc)
    machine_id = await app.state.pool.fetchval("SELECT machine_id FROM incidents WHERE id = $1", incident_id)
    if await app.state.pool.fetchval(
            "SELECT 1 FROM fault_injections WHERE machine_id = $1 AND cleared_at IS NULL", machine_id):
        await _clear_fault(machine_id)
    return {"accepted": "complete"}


@app.post("/api/incidents/{incident_id}/retry", status_code=202)
async def retry_incident(incident_id: int, user: User = Depends(require("operator", "supervisor"))):
    try:
        await app.state.incidents.retry(incident_id)
    except IncidentError as exc:
        raise _incident_error(exc)
    return {"accepted": "retry"}


@app.get("/api/inventory")
async def inventory():
    rows = await app.state.pool.fetch("SELECT * FROM parts_inventory ORDER BY machine_type NULLS LAST, part_number")
    return [dict(r) for r in rows]


# ---------- chat ----------
class ChatTurn(BaseModel):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


@app.post("/api/chat")
async def chat(req: ChatRequest, user: User = Depends(current_user)):
    """Ask the plant assistant. Read-only tools; any signed-in role (it uses the LLM quota)."""
    ing = _ingestor()
    pool = app.state.pool
    try:
        llm = get_llm(temperature=0.1)
    except LLMNotConfigured as exc:
        raise HTTPException(503, str(exc))
    tools = chat_agent.build_chat_tools(pool, app.state.kb, ing.machines, ing.status_of, ing.latest)
    try:
        result = await chat_agent.answer(llm, tools, ing.machines, req.question,
                                         [t.model_dump() for t in req.history])
    except Exception as exc:
        log.exception("chat failed")
        await pool.execute("INSERT INTO chat_messages (user_id, question, error) VALUES ($1, $2, $3)",
                           user.id, req.question, str(exc)[:1000])
        raise HTTPException(502, f"The assistant failed: {str(exc)[:300]}")
    await pool.execute(
        "INSERT INTO chat_messages (user_id, question, answer, tools, tokens, duration_ms) "
        "VALUES ($1, $2, $3, $4::jsonb, $5, $6)",
        user.id, req.question, result["answer"], json.dumps(result["tools"], default=str),
        result["tokens"], result["duration_ms"])
    return result


# ---------- live stream ----------
@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()  # keep the socket open; clients don't need to send anything
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)
