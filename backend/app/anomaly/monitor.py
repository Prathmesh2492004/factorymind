"""Monitor: runs the detectors on every machine every few seconds.

- Keeps a 15-minute rolling buffer per machine (prefilled from TimescaleDB on start-up).
- Learns a healthy baseline per metric, and freezes it while the machine has an open
  anomaly, so a long fault never becomes the "new normal".
- One open anomaly per (machine, metric). It escalates in place
  (statistical_shift -> trend -> limit_breach) and keeps its history, so later the
  agents see one evolving incident instead of a pile of duplicate alerts.
- An anomaly resolves after its condition has been absent for RESOLVE_AFTER_S.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

import asyncpg
import numpy as np

from ..hub import hub
from .detectors import Baseline, Finding, MetricSpec, compute_baseline, evaluate_metric

log = logging.getLogger("monitor")

BUFFER_SECONDS = 16 * 60
BASELINE_FROM_S, BASELINE_TO_S = 900, 120     # healthy baseline = 15 min ago .. 2 min ago (> one load cycle)
INTERVAL_S = 5
RESOLVE_AFTER_S = 20
MAX_HISTORY = 20
METRIC_KEYS = ("temperature", "vibration", "current", "rpm")


def specs_for(machine: dict) -> list[MetricSpec]:
    return [
        MetricSpec("temperature", "Temperature", "°C", 1, machine["temp_warn"], machine["temp_crit"]),
        MetricSpec("vibration", "Vibration", "mm/s", 2, machine["vib_warn"], machine["vib_crit"]),
        MetricSpec("current", "Current", "A", 1, machine["current_warn"], machine["current_crit"]),
        MetricSpec("rpm", "Speed", "rpm", 0),
    ]


@dataclass
class OpenAnomaly:
    id: int
    kind: str
    severity: str
    started_at: datetime
    history: list[dict] = field(default_factory=list)
    absent_since: float | None = None


class Monitor:
    def __init__(self, pool: asyncpg.Pool, machines: dict[str, dict]) -> None:
        self.pool = pool
        self.machines = machines
        self.buffers: dict[str, deque] = {mid: deque(maxlen=BUFFER_SECONDS + 60) for mid in machines}
        self.baselines: dict[tuple[str, str], Baseline] = {}
        self.open: dict[tuple[str, str], OpenAnomaly] = {}

    # ---------- data in ----------
    def add(self, machine_id: str, ts: datetime, values: dict) -> None:
        buf = self.buffers.get(machine_id)
        if buf is not None:
            buf.append((ts.timestamp(), *(np.nan if values[k] is None else values[k] for k in METRIC_KEYS)))

    async def prefill(self) -> None:
        rows = await self.pool.fetch(
            "SELECT machine_id, time, temperature, vibration, current, rpm FROM sensor_readings "
            "WHERE time > now() - make_interval(secs => $1) ORDER BY time",
            float(BUFFER_SECONDS),
        )
        for r in rows:
            self.add(r["machine_id"], r["time"], dict(r))
        log.info("prefilled %d readings", len(rows))

    # ---------- loop ----------
    async def run(self) -> None:
        # Anomalies left open by a previous run can't be tracked any more: close them.
        await self.pool.execute(
            "UPDATE anomalies SET resolved_at = now(), "
            "details = details || '{\"resolution\": \"monitor restarted\"}'::jsonb WHERE resolved_at IS NULL"
        )
        await self.prefill()
        while True:
            started = time.monotonic()
            try:
                await self.evaluate_all()
            except Exception:
                log.exception("monitor cycle failed")
            await asyncio.sleep(max(0.5, INTERVAL_S - (time.monotonic() - started)))

    async def evaluate_all(self) -> None:
        now = time.time()
        for machine_id, machine in self.machines.items():
            buf = self.buffers[machine_id]
            if not buf:
                continue
            data = np.array(buf, dtype=float)
            t = data[:, 0]
            frozen = any(mid == machine_id for (mid, _) in self.open)
            for i, spec in enumerate(specs_for(machine), start=1):
                v = data[:, i]
                key = (machine_id, spec.key)
                if not frozen or key not in self.baselines:
                    mask = (t > now - BASELINE_FROM_S) & (t <= now - BASELINE_TO_S)
                    baseline = compute_baseline(v[mask])
                    if baseline is not None:
                        self.baselines[key] = baseline
                finding = evaluate_metric(spec, t, v, now, self.baselines.get(key))
                await self._reconcile(key, finding, now)

    # ---------- state changes ----------
    async def _reconcile(self, key: tuple[str, str], finding: Finding | None, now: float) -> None:
        machine_id, metric = key
        current = self.open.get(key)

        if finding is None:
            if current is None:
                return
            current.absent_since = current.absent_since or now
            if now - current.absent_since >= RESOLVE_AFTER_S:
                row = await self.pool.fetchrow(
                    "UPDATE anomalies SET resolved_at = now() WHERE id = $1 RETURNING *", current.id
                )
                del self.open[key]
                log.info("resolved anomaly %s on %s/%s", current.id, machine_id, metric)
                await hub.broadcast({"type": "anomaly", "event": "resolved", "data": serialize(row)})
            return

        if current is None:
            history = [{"kind": finding.kind, "severity": finding.severity, "at": _iso(now)}]
            row = await self.pool.fetchrow(
                "INSERT INTO anomalies (machine_id, kind, metric, severity, message, details) "
                "VALUES ($1, $2, $3, $4, $5, $6::jsonb) RETURNING *",
                machine_id, finding.kind, metric, finding.severity, finding.message,
                json.dumps({**finding.details, "history": history}),
            )
            self.open[key] = OpenAnomaly(row["id"], finding.kind, finding.severity, row["started_at"], history)
            log.info("opened anomaly %s: %s / %s", row["id"], machine_id, finding.message)
            await hub.broadcast({"type": "anomaly", "event": "opened", "data": serialize(row)})
            return

        current.absent_since = None
        changed = (finding.kind, finding.severity) != (current.kind, current.severity)
        if changed:
            current.history.append({"kind": finding.kind, "severity": finding.severity, "at": _iso(now)})
            current.history = current.history[-MAX_HISTORY:]
            current.kind, current.severity = finding.kind, finding.severity
        row = await self.pool.fetchrow(
            "UPDATE anomalies SET kind = $2, severity = $3, message = $4, details = $5::jsonb, last_seen_at = now() "
            "WHERE id = $1 RETURNING *",
            current.id, finding.kind, finding.severity, finding.message,
            json.dumps({**finding.details, "history": current.history}),
        )
        await hub.broadcast({"type": "anomaly", "event": "escalated" if changed else "updated", "data": serialize(row)})


def serialize(row: asyncpg.Record | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    if isinstance(out.get("details"), str):
        out["details"] = json.loads(out["details"])
    for k in ("started_at", "last_seen_at", "resolved_at"):
        if out.get(k) is not None:
            out[k] = out[k].isoformat()
    return out


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()
