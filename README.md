# FactoryMind

[![CI](https://github.com/Prathmesh2492004/factorymind/actions/workflows/ci.yml/badge.svg)](https://github.com/Prathmesh2492004/factorymind/actions/workflows/ci.yml)

Predictive maintenance for IoT machines, with AI agents that detect, diagnose and plan repairs.
A human approves every work order before it is created.

**Live demo: [factorymind-eosin.vercel.app](https://factorymind-eosin.vercel.app)** · API:
[factorymind-api.onrender.com](https://factorymind-api.onrender.com/api/health)

The live plant floor, sensor history and knowledge-base search are open to everyone. Injecting faults, running
the agents and the chat need a sign-in; the demo password is shared on request. It runs on free tiers
(Render + Neon + Vercel), so the first request after a quiet spell can take about a minute while the server wakes up.

> **Status: feature-complete and deployed.** Live telemetry, explainable anomaly detection (evaluated on real
> bearing data), a hybrid-search knowledge base, LangGraph agents with human approval, a plant chat assistant,
> logins with roles, an MCP server and CI. How it's deployed: [docs/DEPLOY.md](docs/DEPLOY.md).

## Screenshots

**A bearing fault developing on Coolant Pump 1.** The monitor explains each problem in plain words.

![Plant floor with a critical anomaly on Coolant Pump 1](docs/images/floor.jpg)

**The agents' diagnosis and work order, waiting for a supervisor.** The diagnosis lists its evidence and sources.

![Incident page with the diagnosis, evidence and drafted work order](docs/images/incident.jpg)

| Agent trace: every tool call, time and token count | Ask the plant: answers from live data |
|---|---|
| ![Agent trace](docs/images/trace.jpg) | ![Plant chat](docs/images/chat.jpg) |

<sub>Taken from a local run on 27 December 2026 with a simulated bearing-wear fault.</sub>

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

 anomaly (critical, or open ≥ 30 s) ──► LangGraph: triage ► diagnose ► plan ► ⏸ supervisor approval
                                                   ► reserve parts ► ⏸ technician done ► report ► knowledge base

 "Ask the plant" chat ──► tool-calling assistant ──► live status, history, incidents, parts, knowledge base
 Claude Desktop / any MCP client ──stdio──► MCP server ──► REST API (read-only)
```

The ingestion layer doesn't depend on the hardware: anything that publishes JSON to `factory/<machine_id>/telemetry`
is handled the same way, whether it's the simulator, a dataset replayer or a real ESP32.

| Layer | Tech |
|---|---|
| Frontend | Next.js 16, TypeScript, Tailwind CSS 4, Recharts, WebSockets |
| Backend | FastAPI, asyncpg, aiomqtt, NumPy, pytest |
| Database | PostgreSQL 17 + TimescaleDB (sensor data) + pgvector (HNSW index) + full-text search |
| Agents | LangGraph (interrupts + Postgres checkpointer), LangChain tool calling, Groq (free tier) or local Ollama |
| AI / retrieval | fastembed with BAAI/bge-small-en-v1.5 (runs locally on CPU, no API key) |
| Messaging | MQTT (Eclipse Mosquitto) |
| Auth | Roles (operator, supervisor, technician, admin), scrypt password hashes, HMAC-signed tokens |
| Integrations | MCP server (Model Context Protocol, Python SDK) |
| Infra | Docker Compose, SQL migration runner, GitHub Actions CI, Render / Neon / Vercel deploy config |

## Run it

Requires Docker Desktop and Node 20+.

```bash
cp .env.example .env                         # paste a free key from console.groq.com into GROQ_API_KEY
docker compose up -d --build                 # MQTT, database, backend (:8000), simulator
cd frontend && npm install && npm run dev    # dashboard on http://localhost:3000
```

API docs: http://localhost:8000/docs. On first start the backend downloads the embedding model (~130 MB, once)
and indexes the knowledge base. The anomaly monitor needs about 12 minutes of data to learn each machine's normal
behaviour; limit and sensor checks work immediately.

Sign in with a demo account: `operator`, `supervisor`, `technician` or `admin`. The password is `DEMO_PASSWORD`
from `.env` (default `factorymind`). Dashboards are readable without signing in.

To use a local model instead of Groq, set `LLM_PROVIDER=ollama` and `OLLAMA_MODEL` (for example `qwen3:4b`) in
`.env`. After changing `.env`, run `docker compose up -d backend` (a plain restart does not reload it).

Tests:

```bash
docker compose run --rm --no-deps -v ./backend/tests:/app/tests backend sh -c "pip install -q pytest && pytest -q tests"
# plus the integration tests (agent workflow with a scripted LLM against the database, MCP server over stdio):
docker compose run --rm -e FM_INTEGRATION=1 -e FACTORYMIND_API=http://backend:8000 -v ./backend/tests:/app/tests backend sh -c "pip install -q pytest && pytest -q tests"
```

CI runs all of them on every push, against plain Postgres + pgvector with the embedded simulator (the cloud
setup), plus lint, type check and a production build of the frontend.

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
- **Baselines never mix two runs.** After a restart, only readings from the new run are used. Mixing them could miss
  part of the load cycle and raise false alarms on healthy machines.
- **Faulty data never becomes "normal".** Baselines freeze during an anomaly, and every anomaly period (plus 2
  minutes before it, when the fault was already ramping up) is excluded from baseline data. The periods are read
  back from the database on start-up, so this also holds after a restart in the middle of a fault.
- **One anomaly per machine and metric, escalating in place.** For example: unusual level → rising trend →
  limit breach, with the history kept. The agents get one evolving incident instead of duplicate alerts.
- **Resolves automatically** 20 seconds after the condition clears.
- **Tested against false positives.** Healthy signals across four load-cycle phases, from start-up through 40
  minutes, must raise no alarm.

## Knowledge base (RAG retrieval)

`backend/knowledge/` holds four equipment manuals, two troubleshooting guides and three past incident reports.
The equipment and incidents are fictional, written for this demo. On start-up, changed files are:

1. split into sections by heading, keeping a breadcrumb such as "Failure Modes > Bearing wear";
2. embedded locally with bge-small (384 dimensions) and stored in pgvector with an HNSW index;
3. indexed for Postgres full-text search, with headings weighted higher.

Search combines both rankings with **reciprocal rank fusion**. Semantic search matches meaning ("motor getting hot"
finds "cooling fan cracked"); keyword search matches exact terms like part number `FM-B-6309`. Results can be
filtered by machine type. Try it on the **Knowledge base** page or at `GET /api/knowledge/search?q=...`.

## Agents (LangGraph)

When an anomaly is critical, or stays open for 30 seconds, an incident starts automatically (or click
**Investigate** on the dashboard). The workflow is a LangGraph state graph, checkpointed in Postgres, so a
pending approval survives a backend restart.

| Step | Who | What it does |
|---|---|---|
| Triage | code | Builds a compact context: limits, open anomalies, per-metric now / 60 s max / trend / σ from normal |
| Diagnose | Diagnosis agent | Calls `search_knowledge` and `get_sensor_trend`, then submits a structured diagnosis (fault type, confidence, evidence, urgency, sources) |
| Plan | Planner agent | Calls `check_parts` and `find_technicians`, then submits a work order. Part numbers and technician are validated; errors go back to the model |
| Approval | supervisor (human) | `interrupt()`: **Approve**, **Request changes** (the planner revises; old revision is kept as superseded) or **Reject** |
| Execute | code | Reserves the parts |
| Done | technician (human) | `interrupt()`: marks the work done; parts are consumed |
| Report | Reporter agent | Writes the incident report, which is indexed into the knowledge base for future diagnoses |

Design choices:
- **Structured output through a submit tool.** Each agent finishes by calling `submit_*` with a Pydantic schema.
  Invalid submissions are returned to the model with the validation error, so it works with any tool-calling
  model (Groq or a small local Ollama model), not only providers with native JSON mode.
- **Every step is traced** (`agent_steps`: tool calls, results, outputs, decisions, durations, tokens) and streamed
  live to the **Incidents** page.
- **Scored against ground truth.** The diagnosis is compared with the fault injected in the simulator; the agents
  never see that table. Accuracy is shown on the Incidents page.

## Roles

| Role | Can |
|---|---|
| Operator | Inject demo faults, start investigations, use the chat |
| Supervisor | Everything an operator can, plus approve, revise or reject work orders |
| Technician | Mark approved work done, repair simulated faults, use the chat |
| Admin | Everything, plus re-index the knowledge base |

The backend enforces the roles on every write endpoint, and the UI explains why an action is unavailable. Work
orders record who decided and who completed them.

## Ask the plant (chat)

A tool-calling assistant answers questions such as "Which machines need attention right now?" or "What happened
with pump-1 today?". It calls read-only tools (plant status, anomaly and incident history, sensor statistics,
spare parts, knowledge search), answers with numbers and FM / WO references, and shows which sources it used.
It keeps the conversation, so follow-up questions work. Questions and answers are stored in `chat_messages`.

## MCP server

`app/mcp_server.py` exposes the plant to Claude Desktop or any MCP client, over stdio, with read-only tools:
`plant_status`, `list_anomalies`, `list_incidents`, `get_incident`, `sensor_history`, `search_knowledge`,
`spare_parts`. With the stack running, add this to Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "factorymind": {
      "command": "docker",
      "args": ["exec", "-i", "factorymind-backend-1", "python", "-m", "app.mcp_server"]
    }
  }
}
```

## Evaluation on real bearing data

The anomaly detectors were run, unchanged, on the [CWRU bearing dataset](https://engineering.case.edu/bearingdatacenter)
(real accelerometer data from bearings with seeded inner-race, outer-race and ball defects):

- **Vibration RMS:** all 6 fault recordings flagged critical within the first full window; **0 false alarms** on
  held-out healthy data, including a motor load the baseline never saw.
- **Kurtosis:** misses small ball defects. Ball faults make weaker impacts, which is why the monitor combines
  detectors.
- CWRU defects are abrupt, so this tests detection, not how early slow wear is caught.

Full table, method, caveats and how to reproduce: [backend/eval/RESULTS.md](backend/eval/RESULTS.md).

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
| `GET /api/agents/status` | LLM provider, queue, diagnosis accuracy |
| `GET /api/incidents` · `GET /api/incidents/{id}` | Incidents · detail with work orders and agent trace |
| `POST /api/incidents` | Start an investigation for a machine |
| `POST /api/incidents/{id}/decision` | Supervisor: `approve`, `revise` (with note) or `reject` |
| `POST /api/incidents/{id}/complete` · `POST /api/incidents/{id}/retry` | Mark work done · retry a failed run |
| `GET /api/inventory` | Spare parts with stock and reservations |
| `POST /api/auth/login` · `GET /api/auth/me` | Sign in (returns a token) · current user |
| `POST /api/chat` | Ask the plant assistant (signed in) |
| `WS /ws/live` | Live readings, anomaly, fault, incident and agent-step events |

## Roadmap

- [x] **Week 1:** Simulator, MQTT, TimescaleDB, live dashboard, fault injection
- [x] **Week 2:** Explainable anomaly detection with time-to-limit prediction; hybrid RAG retrieval over manuals and incidents
- [x] **Week 3:** LangGraph agents (Triage → Diagnose → Plan → human approval → Report) with tool calling, approval UI, live trace
- [x] **Week 4:** Chat with plant data, logins and roles, trace timeline with filters
- [x] **Week 5:** MCP server, evaluation on CWRU bearing data, CI, deployed on Render + Neon + Vercel (cloud mode without MQTT; works with TimescaleDB's Apache edition or plain Postgres)
- [ ] **Next:** go live on Render + Neon + Vercel; run-to-failure evaluation (NASA IMS); ESP32 sensor as a real data source
