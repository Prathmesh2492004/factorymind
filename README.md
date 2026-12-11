# FactoryMind

Predictive maintenance for IoT machines, with AI agents that detect, diagnose and plan repairs.
A human approves every work order before it is created.

> **Status: Week 2 done.** Live telemetry, explainable anomaly detection with time-to-limit prediction, and a
> hybrid-search knowledge base (RAG retrieval) over equipment manuals and past incidents.
> The LangGraph agents arrive in week 3.

## Architecture

```
 Simulator (6 machines)  ──MQTT──►  Mosquitto  ──►  FastAPI ingestion ──► TimescaleDB (sensor hypertable)
 (or ESP32 / dataset replay)             ▲                 │
                                         │                 ├──► Anomaly monitor (every 5 s) ──► anomalies table
                                         │                 │
                                         │                 └──WebSocket──►  Next.js dashboard
                 factory/control/* ◄─────┴── REST /api/faults ◄────────────  (fault injection panel)

 knowledge/*.md ──► chunk by heading ──► bge-small embeddings (local) ──► pgvector + Postgres full text
                                                                              │
                                              /api/knowledge/search ◄── hybrid search (RRF)
```

The ingestion layer doesn't depend on the hardware: anything that publishes JSON to `factory/<machine_id>/telemetry`
is handled the same way, whether it's the simulator, a dataset replayer or a real ESP32.

| Layer | Tech |
|---|---|
| Frontend | Next.js 16, TypeScript, Tailwind CSS 4, Recharts, WebSockets |
| Backend | FastAPI, asyncpg, aiomqtt, NumPy, pytest |
| Database | PostgreSQL 17 + TimescaleDB (sensor data) + pgvector (HNSW index) + full-text search |
| AI / retrieval | fastembed with BAAI/bge-small-en-v1.5 (runs locally on CPU, no API key) |
| Messaging | MQTT (Eclipse Mosquitto) |
| Infra | Docker Compose, SQL migration runner |

## Run it

Requires Docker Desktop and Node 20+.

```bash
docker compose up -d --build                 # MQTT, database, backend (:8000), simulator
cd frontend && npm install && npm run dev    # dashboard on http://localhost:3000
```

API docs: http://localhost:8000/docs. On first start the backend downloads the embedding model (~130 MB, once)
and indexes the knowledge base. The anomaly monitor needs about 12 minutes of data to learn each machine's normal
behaviour; limit and sensor checks work immediately.

Tests:

```bash
docker compose run --rm --no-deps -v ./backend/tests:/app/tests backend sh -c "pip install -q pytest && pytest -q tests"
```

## Anomaly detection

Every 5 seconds the monitor runs four detectors per metric of every machine. Each one is explainable and writes a
plain-English message, which the agents will reason over in week 3.

| Detector | Fires when | Example message |
|---|---|---|
| Sensor fault | ≥ 20% of readings missing in the last minute, or ≥ 30% identical (frozen) | "Temperature sensor dropping out: 48% of readings missing in the last minute" |
| Limit breach | 10-second average above the machine's warning / critical limit | "Vibration at 7.06 mm/s, above the warning limit (4.50 mm/s)" |
| Rising trend | steady rise (R² ≥ 0.5), already outside the normal envelope, projected to hit the next limit within 15 min | "Temperature rising 2.00 °C/min, projected to reach the warning limit (80.0 °C) in ~7 min" |
| Unusual level | 30-second average ≥ 4σ from the learned baseline (≥ 6σ is critical) | "Vibration is 15.1σ above normal (2.26 → 3.75 mm/s)" |

Design choices:
- **Baselines span a full load cycle.** Each baseline covers 15 to 2 minutes ago and needs at least 10 minutes of
  data. A shorter baseline sees only part of the normal load swing and raises false alarms (there is a regression
  test for this).
- **Baselines freeze during an anomaly**, so a long fault never becomes the new normal.
- **One anomaly per machine and metric, escalating in place.** For example: unusual level → rising trend →
  limit breach, with the history kept. The agents get one evolving incident instead of duplicate alerts.
- **Resolves automatically** 20 seconds after the condition clears.
- **Tested against false positives.** Healthy signals across four load-cycle phases, from start-up through 40
  minutes, must raise no alarm.

Known limitation: if the backend restarts during a fault, the new baseline is learned from data that includes the fault.

## Knowledge base (RAG retrieval)

`backend/knowledge/` holds four equipment manuals, two troubleshooting guides and three past incident reports.
The equipment and incidents are fictional, written for this demo. On start-up, changed files are:

1. split into sections by heading, keeping a breadcrumb such as "Failure Modes > Bearing wear";
2. embedded locally with bge-small (384 dimensions) and stored in pgvector with an HNSW index;
3. indexed for Postgres full-text search, with headings weighted higher.

Search combines both rankings with **reciprocal rank fusion**. Semantic search matches meaning ("motor getting hot"
finds "cooling fan cracked"); keyword search matches exact terms like part number `FM-B-6309`. Results can be
filtered by machine type. Try it on the **Knowledge base** page or at `GET /api/knowledge/search?q=...`.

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

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/machines` | Machines with latest reading and status |
| `GET /api/machines/{id}/readings?minutes=15` | Time-bucketed history (TimescaleDB) |
| `GET /api/anomalies?status=open\|all` | Anomalies with escalation history |
| `GET /api/knowledge/search?q=&machine_type=&k=` | Hybrid search over the knowledge base |
| `GET /api/knowledge/documents` · `POST /api/knowledge/reindex` | Indexed documents · re-index the folder |
| `POST /api/faults` · `DELETE /api/faults/{machine_id}` | Inject / repair a simulated fault |
| `WS /ws/live` | Live readings, anomaly and fault events |

## Roadmap

- [x] **Week 1:** Simulator, MQTT, TimescaleDB, live dashboard, fault injection
- [x] **Week 2:** Explainable anomaly detection with time-to-limit prediction; hybrid RAG retrieval over manuals and incidents
- [ ] **Week 3:** LangGraph agents (Monitor → Diagnose → Plan → human approval → Report) with tool calling
- [ ] **Week 4:** Work-order approval UI, chat with plant data, auth and roles, agent trace viewer
- [ ] **Week 5:** MCP server, evaluation on NASA IMS / CWRU bearing datasets, CI, deploy
