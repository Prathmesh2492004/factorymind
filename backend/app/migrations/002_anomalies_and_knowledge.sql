-- Week 2: anomaly records + knowledge base for RAG

CREATE TABLE IF NOT EXISTS anomalies (
    id              BIGSERIAL PRIMARY KEY,
    machine_id      TEXT NOT NULL REFERENCES machines(id),
    kind            TEXT NOT NULL,          -- limit_breach | statistical_shift | trend | sensor_fault
    metric          TEXT NOT NULL,          -- temperature | vibration | current | rpm
    severity        TEXT NOT NULL,          -- warning | critical
    message         TEXT NOT NULL,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_anomalies_open ON anomalies (machine_id) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anomalies_started ON anomalies (started_at DESC);

-- Knowledge base: equipment manuals, troubleshooting guides and past incident reports.
CREATE TABLE IF NOT EXISTS documents (
    id              BIGSERIAL PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,   -- file name without extension
    title           TEXT NOT NULL,
    doc_type        TEXT NOT NULL,          -- manual | guide | incident
    machine_type    TEXT,                   -- pump | motor | compressor | fan, NULL = applies to all
    content_hash    TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 384 dims = BAAI/bge-small-en-v1.5, run locally (free, no API key).
CREATE TABLE IF NOT EXISTS doc_chunks (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    heading         TEXT NOT NULL,          -- "Section > Subsection" breadcrumb
    content         TEXT NOT NULL,
    embedding       vector(384) NOT NULL,
    tsv             tsvector GENERATED ALWAYS AS (
                        setweight(to_tsvector('english', heading), 'A') ||
                        setweight(to_tsvector('english', content), 'B')
                    ) STORED,
    UNIQUE (document_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON doc_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON doc_chunks USING gin (tsv);
