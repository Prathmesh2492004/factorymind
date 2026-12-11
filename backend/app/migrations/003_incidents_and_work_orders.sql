-- Week 3: agent incidents, work orders, maintenance resources and the agent trace.
-- LangGraph's own checkpoint tables are created by its PostgresSaver at start-up.

CREATE TABLE IF NOT EXISTS technicians (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    skills          TEXT[] NOT NULL,         -- mechanical | electrical | instrumentation | alignment | vibration
    shift           TEXT NOT NULL,           -- day | night
    on_shift        BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS parts_inventory (
    part_number     TEXT PRIMARY KEY,
    description     TEXT NOT NULL,
    machine_type    TEXT,                    -- NULL = general stores item
    quantity        INTEGER NOT NULL CHECK (quantity >= 0),
    reserved        INTEGER NOT NULL DEFAULT 0 CHECK (reserved >= 0),
    location        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    id                  BIGSERIAL PRIMARY KEY,
    machine_id          TEXT NOT NULL REFERENCES machines(id),
    status              TEXT NOT NULL,       -- investigating | awaiting_approval | approved | rejected | completed | failed
    trigger             TEXT NOT NULL,       -- auto | manual
    trigger_anomaly_id  BIGINT REFERENCES anomalies(id),
    thread_id           TEXT NOT NULL UNIQUE,  -- LangGraph thread (checkpoint) id
    diagnosis           JSONB,
    report              TEXT,
    error               TEXT,
    evaluation          JSONB,               -- diagnosis scored against fault_injections (agents never see this)
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_incidents_machine_open ON incidents (machine_id)
    WHERE status IN ('investigating', 'awaiting_approval', 'approved');

CREATE TABLE IF NOT EXISTS work_orders (
    id                  BIGSERIAL PRIMARY KEY,
    incident_id         BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    machine_id          TEXT NOT NULL REFERENCES machines(id),
    revision            INTEGER NOT NULL DEFAULT 1,
    title               TEXT NOT NULL,
    priority            TEXT NOT NULL,       -- low | medium | high | urgent
    status              TEXT NOT NULL,       -- pending_approval | approved | rejected | superseded | completed
    stop_machine        BOOLEAN NOT NULL DEFAULT FALSE,
    steps               JSONB NOT NULL,      -- ["step 1", "step 2", ...]
    parts               JSONB NOT NULL,      -- [{"part_number", "quantity", "in_stock"}]
    technician_id       INTEGER REFERENCES technicians(id),
    estimated_hours     REAL,
    safety_notes        TEXT,
    decision_note       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_work_orders_incident ON work_orders (incident_id);

-- Every agent step, for the trace viewer: tool calls, tool results, outputs, human decisions.
CREATE TABLE IF NOT EXISTS agent_steps (
    id              BIGSERIAL PRIMARY KEY,
    incident_id     BIGINT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    agent           TEXT NOT NULL,           -- triage | diagnosis | planner | supervisor | reporter | system
    kind            TEXT NOT NULL,           -- tool_call | tool_result | output | decision | error | info
    name            TEXT,
    content         JSONB NOT NULL,
    duration_ms     INTEGER,
    tokens          INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agent_steps_incident ON agent_steps (incident_id, id);

-- Incident reports written by the Reporter agent are indexed as knowledge too ("memory").
-- source distinguishes them from the markdown files, so a folder sync never deletes them.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'file';   -- file | agent

-- Seed data: fictional technicians and stores matching the equipment manuals.
INSERT INTO technicians (name, skills, shift) VALUES
    ('Ravi Kulkarni',  ARRAY['mechanical', 'vibration'],          'day'),
    ('Anita Desai',    ARRAY['electrical'],                        'day'),
    ('Sameer Joshi',   ARRAY['mechanical', 'alignment'],           'day'),
    ('Meera Pillai',   ARRAY['instrumentation', 'electrical'],     'day'),
    ('Kiran Patil',    ARRAY['mechanical', 'electrical'],          'night');

INSERT INTO parts_inventory (part_number, description, machine_type, quantity, location) VALUES
    ('FM-B-6309',      'Bearing 6309-2Z, pump drive end',            'pump',       2, 'Stores A-12'),
    ('FM-B-6307',      'Bearing 6307-2Z, pump non-drive end',        'pump',       2, 'Stores A-12'),
    ('FM-S-CP200',     'Cartridge mechanical seal, FM-CP200',        'pump',       1, 'Stores A-14'),
    ('FM-F-STR40',     'Suction strainer element',                   'pump',       3, 'Stores A-15'),
    ('FM-C-JAW28',     'Jaw coupling spider, size 28',               'pump',       2, 'Stores B-03'),
    ('FM-B-6310',      'Bearing 6310-C3, motor drive end',           'motor',      1, 'Stores A-10'),
    ('FM-B-6208',      'Bearing 6208-C3, motor non-drive end',       'motor',      2, 'Stores A-10'),
    ('FM-FAN-IM15',    'Cooling fan, FM-IM15 motor',                 'motor',      1, 'Stores C-01'),
    ('FM-COV-IM15',    'Fan cover, FM-IM15 motor',                   'motor',      1, 'Stores C-01'),
    ('FM-K-40A',       'Contactor 40 A',                             'motor',      2, 'Electrical store E-2'),
    ('FM-C-JAW38',     'Jaw coupling spider, size 38',               'motor',      1, 'Stores B-03'),
    ('FM-BLT-SPA1250', 'Drive belt set SPA1250 (3 belts)',           'compressor', 1, 'Stores B-07'),
    ('FM-L-SC46',      'Synthetic compressor oil, 9 L',              'compressor', 2, 'Lubricants L-1'),
    ('FM-F-OIL22',     'Oil filter, FM-RS22',                        'compressor', 2, 'Stores B-08'),
    ('FM-F-SEP22',     'Air/oil separator, FM-RS22',                 'compressor', 1, 'Stores B-08'),
    ('FM-F-AIR22',     'Intake air filter, FM-RS22',                 'compressor', 2, 'Stores B-08'),
    ('FM-V-THERMO',    'Thermostatic valve, FM-RS22',                'compressor', 1, 'Stores B-09'),
    ('FM-K-65A',       'Star-delta contactor set 65 A',              'compressor', 1, 'Electrical store E-3'),
    ('FM-IMP-AX90',    'Impeller assembly, FM-AX90 fan',             'fan',        0, 'Stores C-05'),
    ('FM-B-6206',      'Bearing 6206-2RS, fan',                      'fan',        4, 'Stores A-11'),
    ('FM-L-LCX2',      'Lithium-complex bearing grease, 400 g',      NULL,        10, 'Lubricants L-2'),
    ('FM-CBL-M12-5M',  'Sensor cable M12, 5 m',                      NULL,         5, 'Instrument store I-1'),
    ('FM-PT100-6MM',   'PT100 temperature probe, 6 mm',              NULL,         3, 'Instrument store I-1'),
    ('FM-TX-420',      'Temperature transmitter 4-20 mA',            NULL,         2, 'Instrument store I-2')
ON CONFLICT (part_number) DO NOTHING;
