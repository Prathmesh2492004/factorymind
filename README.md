# FactoryMind

Predictive maintenance for IoT machines, with AI agents that detect, diagnose and plan repairs.
A human approves every work order before it is created.

> **Status: Week 1 done.** Live telemetry pipeline, time-series storage, real-time dashboard and fault injection.
> Agents (LangGraph) arrive in weeks 2–3.

## Architecture

```
 Simulator (6 machines)  ──MQTT──►  Mosquitto  ──►  FastAPI ingestion ──► TimescaleDB (hypertable)
 (or ESP32 / dataset replay)             ▲                 │
                                         │                 └──WebSocket──►  Next.js dashboard
                 factory/control/* ◄─────┴── REST /api/faults ◄────────────  (fault injection panel)
```

The ingestion layer doesn't depend on the hardware: anything that publishes JSON to `factory/<machine_id>/telemetry`
is handled the same way, whether it's the simulator, a dataset replayer or a real ESP32.

| Layer | Tech |
|---|---|
| Frontend | Next.js 16, TypeScript, Tailwind CSS 4, Recharts, WebSockets |
| Backend | FastAPI, asyncpg, aiomqtt |
| Database | PostgreSQL 17 + TimescaleDB (sensor data) + pgvector (RAG, week 2) |
| Messaging | MQTT (Eclipse Mosquitto) |
| Infra | Docker Compose |

## Run it

Requires Docker Desktop and Node 20+.

```bash
docker compose up -d --build      # MQTT, database, backend (:8000), simulator
cd frontend && npm install && npm run dev   # dashboard on http://localhost:3000
```

API docs: http://localhost:8000/docs

## Simulated faults

Each fault ramps from 0 to full severity over a configurable time, so it can be caught early.

| Fault | Signature |
|---|---|
| `bearing_wear` | Vibration rises with impact spikes, slow temperature rise |
| `overheating` | Temperature climbs steadily, slight current increase |
| `electrical_fault` | Current surges and gets noisy, RPM drops |
| `misalignment` | Oscillating vibration, small current increase |
| `sensor_failure` | Temperature probe drops out, then freezes at a stale value |

Injected faults are recorded in `fault_injections` as ground truth. The agents never read this table.
It exists to score their diagnoses (evaluation set).

## Roadmap

- [x] **Week 1:** Simulator, MQTT, TimescaleDB, live dashboard, fault injection
- [ ] **Week 2:** Anomaly detection (z-score / Isolation Forest, stuck-sensor detection), RAG over machine manuals (pgvector)
- [ ] **Week 3:** LangGraph agents (Monitor → Diagnose → Plan → human approval → Report) with tool calling
- [ ] **Week 4:** Work-order approval UI, chat with plant data, auth and roles, agent trace viewer
- [ ] **Week 5:** MCP server, evaluation on NASA IMS / CWRU bearing datasets, CI, deploy
