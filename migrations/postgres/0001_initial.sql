-- Phase 0 baseline schema. Phase 1 will switch the runtime from JSONL to real
-- Postgres; this file lands the canonical DDL so that swap is mechanical.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS customers (
    id                   TEXT PRIMARY KEY,
    name                 TEXT NOT NULL,
    industry             TEXT NOT NULL,
    tier                 TEXT NOT NULL,
    region               TEXT NOT NULL,
    currency             TEXT NOT NULL,
    headquarters_pop     TEXT NOT NULL,
    contract_years       INT  NOT NULL,
    churn_risk           TEXT NOT NULL,
    nps_score            INT  NOT NULL,
    payment_status       TEXT NOT NULL,
    tickets_last_quarter INT  NOT NULL,
    expansion_signals    TEXT NOT NULL,
    is_anchor            BOOLEAN NOT NULL,
    secondary_pops       TEXT[] DEFAULT '{}',
    created_at           TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS services (
    id                   TEXT PRIMARY KEY,
    customer_id          TEXT NOT NULL REFERENCES customers(id),
    product_id           TEXT NOT NULL,
    service_class        TEXT NOT NULL,
    overlay_class        TEXT,
    commercial_tier      TEXT NOT NULL,
    bandwidth_gbps       NUMERIC NOT NULL,
    endpoint_a_pop       TEXT NOT NULL,
    endpoint_b_pop       TEXT NOT NULL,
    monthly_recurring_charge_eur NUMERIC NOT NULL,
    currency             TEXT NOT NULL,
    activation_date      DATE NOT NULL,
    contract_end_date    DATE NOT NULL,
    dscp_mark            TEXT,
    dscp_value           INT,
    service_path         JSONB,
    path_segments        JSONB,
    carrier_constraints  JSONB,
    contracted_sla       JSONB NOT NULL,
    created_at           TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS services_by_customer ON services(customer_id);
CREATE INDEX IF NOT EXISTS services_by_endpoint_a ON services(endpoint_a_pop);
CREATE INDEX IF NOT EXISTS services_by_endpoint_b ON services(endpoint_b_pop);

CREATE TABLE IF NOT EXISTS history (
    sample_time TIMESTAMPTZ NOT NULL,
    link_id     TEXT NOT NULL,
    counter     TEXT NOT NULL,
    value       NUMERIC NOT NULL
) PARTITION BY RANGE (sample_time);

CREATE INDEX IF NOT EXISTS history_by_link_time ON history(link_id, sample_time DESC);

CREATE TABLE IF NOT EXISTS audit_chain (
    seq          BIGSERIAL PRIMARY KEY,
    timestamp    TIMESTAMPTZ DEFAULT NOW(),
    actor        TEXT NOT NULL,
    action       TEXT NOT NULL,
    input_hash   TEXT NOT NULL,
    output_hash  TEXT NOT NULL,
    payload      JSONB NOT NULL,
    chain_hash   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    customer_id  TEXT NOT NULL REFERENCES customers(id),
    status       TEXT NOT NULL,
    created_by   TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL,
    contributors TEXT[] NOT NULL,
    conversation_thread_ids TEXT[] DEFAULT '{}',
    artifacts    TEXT[] DEFAULT '{}',
    audit_log    JSONB DEFAULT '[]',
    version      INT NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS wiki_embeddings (
    id           BIGSERIAL PRIMARY KEY,
    source_path  TEXT NOT NULL,
    chunk_index  INT  NOT NULL,
    content      TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    embedding    vector(768),
    UNIQUE (source_path, chunk_index)
);

CREATE INDEX IF NOT EXISTS wiki_embeddings_ivf
    ON wiki_embeddings USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);
