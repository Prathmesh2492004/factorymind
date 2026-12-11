-- Logins and roles. Demo accounts are created by the backend on first start (auth.ensure_demo_users).
CREATE TABLE IF NOT EXISTS users (
    id             SERIAL PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('operator', 'supervisor', 'technician', 'admin')),
    password_hash  TEXT NOT NULL,
    technician_id  INT REFERENCES technicians(id),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Who did what: decisions and completions now record the signed-in user.
ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS decided_by TEXT;
ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS completed_by TEXT;

-- Chat conversations with the plant assistant (kept for the trace and for evaluation).
CREATE TABLE IF NOT EXISTS chat_messages (
    id          BIGSERIAL PRIMARY KEY,
    user_id     INT REFERENCES users(id) ON DELETE SET NULL,
    question    TEXT NOT NULL,
    answer      TEXT,
    tools       JSONB NOT NULL DEFAULT '[]',
    tokens      INT,
    duration_ms INT,
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
