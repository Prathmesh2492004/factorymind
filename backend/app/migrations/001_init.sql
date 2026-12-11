-- FactoryMind schema (week 1: machines + sensor time-series)
-- TimescaleDB is used when the server has it (local Docker); managed Postgres without it
-- (e.g. Neon) falls back to a plain table, and the backend deletes old readings itself.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb') THEN
        CREATE EXTENSION IF NOT EXISTS timescaledb;
    END IF;
END $$;
CREATE EXTENSION IF NOT EXISTS vector;  -- used by the RAG layer in week 2

CREATE TABLE IF NOT EXISTS machines (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    type            TEXT NOT NULL,          -- pump | motor | compressor | fan
    location        TEXT NOT NULL,
    -- Operating limits used for rule-based health status
    temp_warn       REAL NOT NULL,
    temp_crit       REAL NOT NULL,
    vib_warn        REAL NOT NULL,
    vib_crit        REAL NOT NULL,
    current_warn    REAL NOT NULL,
    current_crit    REAL NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    time            TIMESTAMPTZ NOT NULL,
    machine_id      TEXT NOT NULL REFERENCES machines(id),
    temperature     REAL,       -- °C
    vibration       REAL,       -- mm/s RMS
    current         REAL,       -- A
    rpm             REAL
);

CREATE INDEX IF NOT EXISTS idx_readings_machine_time ON sensor_readings (machine_id, time DESC);

-- Hypertable (+ 7-day retention where the license allows it) when TimescaleDB is available.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        PERFORM create_hypertable('sensor_readings', 'time', if_not_exists => TRUE);
        -- Retention policies need the community license; the Apache edition (e.g. on Neon) refuses
        -- them, and then the backend deletes old readings itself (Ingestor.prune_forever).
        BEGIN
            PERFORM add_retention_policy('sensor_readings', INTERVAL '7 days', if_not_exists => TRUE);
        EXCEPTION WHEN feature_not_supported THEN
            RAISE NOTICE 'retention policy not available (%), the backend will prune readings', SQLERRM;
        END;
    END IF;
END $$;

-- Ground truth of injected faults. Agents never read this table:
-- it exists to score the agents' diagnoses later (evaluation set).
CREATE TABLE IF NOT EXISTS fault_injections (
    id              BIGSERIAL PRIMARY KEY,
    machine_id      TEXT NOT NULL REFERENCES machines(id),
    fault_type      TEXT NOT NULL,
    ramp_seconds    INTEGER NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    cleared_at      TIMESTAMPTZ
);

INSERT INTO machines (id, name, type, location, temp_warn, temp_crit, vib_warn, vib_crit, current_warn, current_crit) VALUES
    ('pump-1',       'Coolant Pump 1',      'pump',       'Line A', 70, 85, 4.5, 7.1, 18, 22),
    ('pump-2',       'Coolant Pump 2',      'pump',       'Line A', 70, 85, 4.5, 7.1, 18, 22),
    ('motor-1',      'Conveyor Motor 1',    'motor',      'Line B', 80, 95, 2.8, 4.5, 30, 36),
    ('motor-2',      'Conveyor Motor 2',    'motor',      'Line B', 80, 95, 2.8, 4.5, 30, 36),
    ('compressor-1', 'Air Compressor 1',    'compressor', 'Utility', 90, 105, 7.1, 11.2, 45, 52),
    ('fan-1',        'Exhaust Fan 1',       'fan',        'Utility', 60, 75, 4.5, 7.1, 10, 13)
ON CONFLICT (id) DO NOTHING;
