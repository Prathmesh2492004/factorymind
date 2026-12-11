from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

import asyncpg
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import settings
from .hub import hub
from .ingest import Ingestor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")

FAULT_TYPES = {
    "bearing_wear": "Bearing wear: rising vibration with impact spikes, slow temperature rise",
    "overheating": "Cooling failure: temperature climbs steadily, slight current increase",
    "electrical_fault": "Electrical fault: current surges and becomes noisy, RPM drops",
    "misalignment": "Shaft misalignment: oscillating vibration, small current increase",
    "sensor_failure": "Sensor failure: temperature probe drops out and freezes at a stale value",
}


async def _connect_db() -> asyncpg.Pool:
    for attempt in range(30):
        try:
            return await asyncpg.create_pool(settings.database_url, min_size=1, max_size=10)
        except (OSError, asyncpg.PostgresError) as exc:
            log.warning("database not ready (%s), retry %d", exc, attempt + 1)
            await asyncio.sleep(2)
    raise RuntimeError("could not connect to database")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await _connect_db()
    ingestor = Ingestor(pool)
    await ingestor.load_machines()
    app.state.pool = pool
    app.state.ingestor = ingestor
    tasks = [asyncio.create_task(ingestor.run()), asyncio.create_task(ingestor.flush_forever())]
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
    return {"status": "ok", "mqtt_connected": ing.mqtt_connected,
            "readings_ingested": ing.readings_ingested, "live_clients": len(hub.clients)}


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
