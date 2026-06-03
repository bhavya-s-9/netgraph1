"""Apply Postgres (Alembic) + Neo4j migrations in the canonical order.

Per ADR-0014 + `docs_netgraph/09-operations_runtime.md`.

Usage:
    python scripts/apply_migrations.py            # postgres + neo4j
    python scripts/apply_migrations.py --pg-only  # postgres only
    python scripts/apply_migrations.py --neo-only # neo4j only
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.common.logging import configure_logging, logger  # noqa: E402


def apply_postgres() -> int:
    log = logger.bind(process="migrate")
    log.info("alembic upgrade head")
    proc = subprocess.run(  # noqa: S603, S607
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(ROOT / "migrations" / "postgres" / "alembic.ini"),
            "upgrade",
            "head",
        ],
        cwd=str(ROOT),
        check=False,
    )
    return proc.returncode


def apply_neo4j() -> int:
    from migrations.neo4j.apply import apply_all

    return apply_all()


def main() -> int:
    configure_logging("migrate")
    parser = argparse.ArgumentParser(description="apply NetGraph migrations")
    parser.add_argument("--pg-only", action="store_true")
    parser.add_argument("--neo-only", action="store_true")
    args = parser.parse_args()

    if not args.neo_only:
        rc = apply_postgres()
        if rc != 0:
            return rc
    if not args.pg_only:
        rc = apply_neo4j()
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
