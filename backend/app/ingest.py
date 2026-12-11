"""MQTT ingestion: telemetry -> TimescaleDB (batched) + live WebSocket fan-out.

The ingestion layer is hardware-agnostic: anything that publishes JSON to
factory/<machine_id>/telemetry (the simulator, a dataset replayer, an ESP32)
is treated the same way.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone

import aiomqtt
import asyncpg

from .config import settings
from .health import metric_levels, overall_status
from .hub import hub

log = logging.getLogger("ingest")

METRICS = ("temperature", "vibration", "current", "rpm")


class Ingestor:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool
        self.machines: dict[str, dict] = {}
        self.latest: dict[str, dict] = {}            # machine_id -> last enriched reading
        self.last_seen: dict[str, float] = {}         # machine_id -> monotonic time
        self.buffer: list[tuple] = []
        self.client: aiomqtt.Client | None = None
        self.mqtt_connected = False
        self.readings_ingested = 0
        self.on_reading = None   # callback(machine_id, ts, values), set by the anomaly monitor

    async def load_machines(self) -> None:
        rows = await self.pool.fetch("SELECT * FROM machines ORDER BY id")
        self.machines = {r["id"]: dict(r) for r in rows}

    # ---------- MQTT ----------
    async def run(self) -> None:
        while True:
            try:
                async with aiomqtt.Client(settings.mqtt_host, settings.mqtt_port, identifier="factorymind-backend") as client:
                    self.client = client
                    self.mqtt_connected = True
                    log.info("connected to MQTT %s:%s", settings.mqtt_host, settings.mqtt_port)
                    await client.subscribe("factory/+/telemetry")
                    await client.subscribe("factory/sim/online", qos=1)
                    async for message in client.messages:
                        try:
                            await self.handle(message)
                        except Exception:
                            log.exception("failed to handle message on %s", message.topic)
            except aiomqtt.MqttError as exc:
                log.warning("MQTT connection lost (%s); retrying in 3s", exc)
            finally:
                self.client = None
                self.mqtt_connected = False
            await asyncio.sleep(3)

    async def publish(self, topic: str, payload: dict) -> None:
        if self.client is None:
            raise RuntimeError("MQTT broker not connected")
        await self.client.publish(topic, json.dumps(payload), qos=1)

    async def handle(self, message: aiomqtt.Message) -> None:
        payload = json.loads(message.payload)
        topic = message.topic.value

        if topic == "factory/sim/online":
            # Simulator restarted, so it no longer has any active faults.
            await self.pool.execute("UPDATE fault_injections SET cleared_at = now() WHERE cleared_at IS NULL")
            await hub.broadcast({"type": "faults_changed"})
            return

        machine_id = topic.split("/")[1]
        machine = self.machines.get(machine_id)
        if machine is None:
            log.warning("telemetry from unknown machine %s", machine_id)
            return

        ts = _parse_ts(payload.get("ts"))
        values = {m: _num(payload.get(m)) for m in METRICS}
        levels = metric_levels(values, machine)
        reading = {"machine_id": machine_id, "ts": ts.isoformat(), **values,
                   "levels": levels, "status": overall_status(levels)}

        self.latest[machine_id] = reading
        self.last_seen[machine_id] = time.monotonic()
        self.buffer.append((ts, machine_id, *(values[m] for m in METRICS)))
        if self.on_reading is not None:
            self.on_reading(machine_id, ts, values)
        await hub.broadcast({"type": "reading", "data": reading})

    # ---------- DB writer ----------
    async def flush_forever(self) -> None:
        while True:
            await asyncio.sleep(1)
            if not self.buffer:
                continue
            batch, self.buffer = self.buffer, []
            try:
                await self.pool.copy_records_to_table(
                    "sensor_readings", records=batch,
                    columns=["time", "machine_id", *METRICS],
                )
                self.readings_ingested += len(batch)
            except Exception:
                log.exception("failed to write %d readings", len(batch))

    def status_of(self, machine_id: str) -> str:
        seen = self.last_seen.get(machine_id)
        if seen is None or time.monotonic() - seen > settings.offline_after_seconds:
            return "offline"
        return self.latest[machine_id]["status"]


def _num(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _parse_ts(value) -> datetime:
    if isinstance(value, str):
        try:
            ts = datetime.fromisoformat(value)
            return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)
