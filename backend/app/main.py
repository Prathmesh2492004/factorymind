from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import db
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
    ingestor = Ingestor(pool)
    await ingestor.load_machines()
    monitor = Monitor(pool, ingestor.machines)
    ingestor.on_reading = monitor.add
    kb = KnowledgeBase(pool)
    app.state.pool = pool
    app.state.ingestor = ingestor
    app.state.kb = kb
    app.state.monitor = monitor
    tasks = [
        asyncio.create_task(ingestor.run()),
        asyncio.create_task(ingestor.flush_forever()),
        asyncio.create_task(monitor.run()),
        asyncio.create_task(kb.sync_folder_in_background()),
    ]
    yield
    for t in tasks:
        t.cancel()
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
    # Aim for ~600 points whatever the window, using TimescaleDB time buckets.
    bucket_seconds = max(1, (minutes * 60) // 600)
    rows = await app.state.pool.fetch(
        """
        SELECT time_bucket(make_interval(secs => $3), time) AS ts,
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
async def inject_fault(req: FaultRequest):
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
async def clear_fault(machine_id: str):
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
async def reindex_knowledge():
    return await app.state.kb.sync_folder()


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
