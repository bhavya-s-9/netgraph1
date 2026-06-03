-- NetGraph audit chain SQLite schema.
-- Per docs_netgraph/04-data_model.md + ADR-0011.
-- Single-writer, WAL mode, hash-chained.

PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS audit_chain (
    seq           INTEGER PRIMARY KEY AUTOINCREMENT,
    prev_hash     TEXT NOT NULL,
    event_type    TEXT NOT NULL,
    tenant_id     TEXT NOT NULL,
    situation_id  TEXT,
    agent         TEXT,
    actor         TEXT,
    payload       TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,
    this_hash     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_situation ON audit_chain(situation_id);
CREATE INDEX IF NOT EXISTS idx_audit_event_type ON audit_chain(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_recorded_at ON audit_chain(recorded_at);
CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_chain(tenant_id);

CREATE TABLE IF NOT EXISTS audit_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO audit_meta (key, value) VALUES ('schema_version', '1');
INSERT OR IGNORE INTO audit_meta (key, value) VALUES ('genesis_hash', '0000000000000000000000000000000000000000000000000000000000000000');
