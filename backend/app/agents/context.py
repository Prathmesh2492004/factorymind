"""Deterministic context gathering (the Triage step).

Facts that can be computed are computed here instead of asking the LLM to
fetch them one tool call at a time: faster, cheaper on free-tier token limits,
and more reliable.
"""

from __future__ import annotations

import time

import asyncpg
import numpy as np

from ..anomaly.monitor import Monitor, specs_for

ANOMALY_LABEL = {
    "limit_breach": "Limit breach",
    "statistical_shift": "Unusual level",
    "trend": "Rising trend",
    "sensor_fault": "Sensor fault",
}


def _metric_summary(t: np.ndarray, v: np.ndarray, now: float, baseline) -> dict:
    out: dict = {}
    last60 = v[t > now - 60]
    out["missing_pct_60s"] = round(float(np.isnan(last60).mean() * 100), 1) if last60.size else None
    recent = v[(t > now - 30) & ~np.isnan(v)]
    if recent.size:
        out["now"] = round(float(recent.mean()), 3)
        out["max_60s"] = round(float(np.nanmax(last60)), 3) if np.any(~np.isnan(last60)) else None
    mask = (t > now - 180) & ~np.isnan(v)
    if mask.sum() >= 60:
        slope = np.polyfit(t[mask] - now, v[mask], 1)[0]
        out["trend_per_min"] = round(float(slope * 60), 4)
    if baseline is not None:
        out["normal_mean"] = round(baseline.mean, 3)
        out["normal_std"] = round(baseline.std, 3)
        if "now" in out:
            out["z"] = round((out["now"] - baseline.mean) / baseline.std, 1)
    return out


async def build_context(pool: asyncpg.Pool, monitor: Monitor, machine: dict) -> dict:
    machine_id = machine["id"]
    anomalies = await pool.fetch(
        "SELECT kind, metric, severity, message, started_at FROM anomalies "
        "WHERE machine_id = $1 AND resolved_at IS NULL ORDER BY started_at", machine_id,
    )
    now = time.time()
    metrics: dict[str, dict] = {}
    buf = monitor.buffers.get(machine_id)
    if buf:
        data = np.array(buf, dtype=float)
        for i, spec in enumerate(specs_for(machine), start=1):
            metrics[spec.key] = {
                "unit": spec.unit,
                **_metric_summary(data[:, 0], data[:, i], now, monitor.baselines.get((machine_id, spec.key))),
            }
    return {
        "machine": {k: machine[k] for k in ("id", "name", "type", "location")},
        "limits": {
            "temperature": [round(machine["temp_warn"], 2), round(machine["temp_crit"], 2), "°C"],
            "vibration": [round(machine["vib_warn"], 2), round(machine["vib_crit"], 2), "mm/s"],
            "current": [round(machine["current_warn"], 2), round(machine["current_crit"], 2), "A"],
        },
        "anomalies": [
            {"kind": a["kind"], "metric": a["metric"], "severity": a["severity"], "message": a["message"],
             "started_at": a["started_at"].isoformat()}
            for a in anomalies
        ],
        "metrics": metrics,
    }


def context_to_text(ctx: dict) -> str:
    m = ctx["machine"]
    lines = [f"Machine: {m['name']} ({m['id']}), type {m['type']}, location {m['location']}"]
    lims = "; ".join(f"{k} warn {w} / crit {c} {u}" for k, (w, c, u) in ctx["limits"].items())
    lines.append(f"Operating limits: {lims}")
    lines.append("Open anomalies:" if ctx["anomalies"] else "Open anomalies: none")
    for a in ctx["anomalies"]:
        lines.append(f"- [{a['severity']}] {ANOMALY_LABEL.get(a['kind'], a['kind'])} on {a['metric']}: {a['message']}")
    lines.append("Sensor summary (now = last 30 s average; normal = learned healthy baseline):")
    for key, s in ctx["metrics"].items():
        parts = [f"now {s.get('now', 'n/a')} {s['unit']}"]
        if "normal_mean" in s:
            parts.append(f"normal {s['normal_mean']} ± {s['normal_std']}" + (f" (z {s['z']})" if "z" in s else ""))
        if "trend_per_min" in s:
            parts.append(f"trend {s['trend_per_min']:+} {s['unit']}/min over 3 min")
        if s.get("max_60s") is not None:
            parts.append(f"max last 60 s {s['max_60s']}")
        if s.get("missing_pct_60s"):
            parts.append(f"{s['missing_pct_60s']}% readings missing")
        lines.append(f"- {key}: " + ", ".join(parts))
    return "\n".join(lines)
