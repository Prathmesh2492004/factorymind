# Deploying FactoryMind (free tier)

Everything here is free, with no card needed: **Neon** (Postgres + pgvector), **Render** (backend container) and
**Vercel** (frontend). The cloud setup differs from local Docker Compose in two ways, both handled by settings:

| | Local (Docker Compose) | Cloud |
|---|---|---|
| Simulator | separate container, talks MQTT via Mosquitto | runs inside the backend (`SIMULATOR_MODE=embedded`) |
| Database | TimescaleDB + pgvector (hypertable, 7-day retention) | plain Postgres + pgvector; the backend deletes readings older than `READINGS_RETENTION_HOURS` |

Both paths are tested in CI (cloud) and locally (Compose).

## 1. Database: Neon

1. Create a project at neon.tech (Postgres 17).
2. In the SQL editor run `CREATE EXTENSION IF NOT EXISTS vector;` (the migrations do this too, but it confirms
   the extension is allowed).
3. Copy the **direct** connection string (not the pooled one: asyncpg uses prepared statements, which the
   pooler in transaction mode doesn't support). It ends with `?sslmode=require`.

## 2. Backend: Render

1. On render.com: **New → Blueprint**, pick this repository. Render reads `render.yaml`.
2. Fill in the secret values it asks for:
   - `DATABASE_URL`: the Neon direct connection string
   - `GROQ_API_KEY`: a free key from console.groq.com
   - `CORS_ORIGINS`: the Vercel URL from step 3 (you can set it after the first frontend deploy)
   - `DEMO_PASSWORD`: the password for the demo accounts
3. Deploy. The first start runs the migrations, creates the demo users, downloads the embedding model and
   indexes the knowledge base (about a minute). Check `https://<service>.onrender.com/api/health`.

If you change an environment variable later, change it in the Render dashboard: Render does not always apply
value changes from `render.yaml` to an existing service.

## 3. Frontend: Vercel

1. On vercel.com: **Add New → Project**, import this repository, set **Root Directory** to `frontend`.
2. Add the environment variable `NEXT_PUBLIC_API_URL` = `https://<service>.onrender.com` and deploy.
3. Put the Vercel URL into `CORS_ORIGINS` on Render.

When setting variables with a CLI from Windows, don't pipe values from PowerShell 5.1: it adds an invisible
byte-order mark to the value. Use the dashboards or Git Bash.

## What to expect on free plans

- **Render sleeps after 15 minutes without requests.** The first visit then takes about a minute, and the
  simulator restarts with it. The anomaly monitor needs about 12 minutes of data to learn each machine's normal
  behaviour again (limit and sensor checks work right away), so open the dashboard a while before a demo.
- **512 MB of memory.** The embedding model runs on ONNX (no PyTorch) to fit.
- **Groq free tier** has daily token limits; one agent investigation uses about 12,000 tokens. Set
  `AGENTS_AUTO_TRIGGER=false` if a public demo should only investigate when someone clicks **Investigate**.
- **Neon free plan** has 0.5 GB of storage; with `READINGS_RETENTION_HOURS=24` the readings stay well under that.
