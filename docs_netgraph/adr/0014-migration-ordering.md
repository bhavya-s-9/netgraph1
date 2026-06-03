# ADR-0014 — Cross-database migration ordering

**Status**: Accepted
**Date**: 2026-05-27

---

## Context

Three databases require migrations at startup or schema-change events:

1. **Postgres** (Alembic) — main relational + pgvector
2. **Neo4j** (custom runner) — graph constraints + indexes
3. **SQLite** (audit) — append-only, schema rarely changes (versioned via `_meta_version` row)

Migrations across DBs may have dependencies. Sim startup depends on all three being ready. A wrong order can cause spurious failures (e.g. sim writes a device to Postgres before the Neo4j device constraint exists, then Neo4j load fails on conflict).

## Decision

Migration order is **deterministic and sequential**:

1. **Postgres first** via `alembic upgrade head`
2. **Neo4j second** via `python migrations/neo4j/apply.py`
3. **SQLite audit** lazy — checked on first audit write, schema bootstrapped if missing

Both Postgres and Neo4j must complete successfully **before** sim startup. start.py enforces this:

```
1. Verify Postgres reachable; apply Postgres migrations
2. Verify Neo4j reachable; apply Neo4j migrations
3. Start sim (which requires both)
4. Sim creates audit.db file via first audit write
5. Other processes start
```

Within each DB:
- **Postgres**: Alembic version chain (001 → 002 → ... → head). Each migration idempotent via `IF NOT EXISTS` or `IF EXISTS`.
- **Neo4j**: numbered cypher files, applied in order. Each statement uses `CREATE ... IF NOT EXISTS` for constraints/indexes. Data mutations use `MERGE` not `CREATE`.
- **SQLite audit**: schema declared in init script. Version row updated only via explicit upgrade.

## Cross-DB sequencing rules

| Scenario | Rule |
|---|---|
| New table needed in both | Postgres first, then Neo4j references it (e.g. `devices.hostname` column drives `(:Device {hostname})` ) |
| Index added on both | Order doesn't matter for indexes (additive) |
| Column drop in Postgres | Drop in Neo4j first (Neo4j may reference via property reads), then Postgres |
| Audit schema change | Audit schema rarely changes; if it does, drain in-flight writes first, then upgrade |

## Idempotency rules

Every migration script:

1. Re-runnable without error (idempotent)
2. Detect-and-skip if already applied
3. Atomic — partial application not allowed (use transactions where possible)
4. Reversible — paired with downgrade where feasible

For Neo4j (which doesn't support transactions across DDL), use the `_Migration` node tracker as documented in `09-operations_runtime.md`.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Parallel migration | Unnecessary — startup not latency-critical |
| Neo4j first | Neo4j topology depends on Postgres tenants table existing for foreign-key intent (loose coupling) |
| All migrations in-process at sim startup | Couples sim startup to schema management; bad separation |
| Use Liquibase for both DBs | Adds infrastructure for marginal gain |

## Consequences

Positive:
- Deterministic, easy to reason about
- Each DB's migration tool is best-of-breed for its DB
- Failures localised — Postgres failure surfaces before Neo4j is touched
- Re-runnable safely

Negative:
- Sequential — slower than parallel (but startup is one-shot)
- Cross-DB schema changes require two PRs (one per DB tool)

## Reversibility

The decision affects ops process, not data. Changing order requires only updating `start.py`. Existing data unaffected.

## References

- `04-schema_addenda.md` — table definitions
- `09-operations_runtime.md` — migration runner and startup ordering
