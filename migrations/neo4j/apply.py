"""Neo4j migration runner.

Reads ordered `migrations/neo4j/NNN_*.cypher` files and applies any that
haven't been recorded as a `:_Migration` node yet. Also picks up
`NNN_*.py` modules — used when a migration needs procedural logic that a
flat `.cypher` script cannot express (e.g. parameter-driven UNWIND, label
introspection, conditional rewrites). Per
`docs_netgraph/09-operations_runtime.md` + ADR-0014.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.common.config import settings  # noqa: E402
from src.common.logging import configure_logging, logger  # noqa: E402

MIGRATIONS_DIR = Path(__file__).resolve().parent
VERSION_RE = re.compile(r"^(\d{3})_.+\.(cypher|py)$")


def _split_statements(text: str) -> list[str]:
    """Split a .cypher file on `;` while ignoring lines inside `//` comments."""
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("//"):
            continue
        cleaned_lines.append(line)
    body = "\n".join(cleaned_lines)
    return [s.strip() for s in body.split(";") if s.strip()]


def _ensure_migration_constraint(session) -> None:
    session.run(
        "CREATE CONSTRAINT migration_version IF NOT EXISTS "
        "FOR (m:_Migration) REQUIRE m.version IS UNIQUE"
    )


def _applied_versions(session) -> set[int]:
    result = session.run("MATCH (m:_Migration) RETURN m.version AS v")
    return {int(record["v"]) for record in result}


def _record_applied(session, version: int, filename: str) -> None:
    session.run(
        "MERGE (m:_Migration {version: $v}) "
        "SET m.file = $f, m.applied_at = datetime()",
        v=version,
        f=filename,
    )


def _load_py_migration(path: Path) -> object:
    """Import a NNN_*.py migration file as an isolated module."""
    spec = importlib.util.spec_from_file_location(f"_neo4j_migration_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load migration spec: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _apply_py(session, path: Path) -> None:
    module = _load_py_migration(path)
    up = getattr(module, "up", None)
    if not callable(up):
        raise AttributeError(f"{path.name} missing callable `up(session)`")
    up(session)


def _apply_cypher(session, path: Path) -> None:
    statements = _split_statements(path.read_text(encoding="utf-8"))
    for stmt in statements:
        session.run(stmt)


def _discover() -> list[tuple[int, Path]]:
    out: list[tuple[int, Path]] = []
    for path in MIGRATIONS_DIR.iterdir():
        if not path.is_file():
            continue
        match = VERSION_RE.match(path.name)
        if not match:
            continue
        out.append((int(match.group(1)), path))
    out.sort(key=lambda x: x[0])
    return out


def apply_all() -> int:
    configure_logging("neo4j_migrate")
    log = logger.bind(process="neo4j_migrate")

    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )
    try:
        with driver.session(database=settings.neo4j_database) as session:
            _ensure_migration_constraint(session)
            applied = _applied_versions(session)

            applied_count = 0
            for version, path in _discover():
                if version in applied:
                    log.info("already applied", version=version, file=path.name)
                    continue
                log.info("applying", version=version, file=path.name)
                if path.suffix == ".py":
                    _apply_py(session, path)
                else:
                    _apply_cypher(session, path)
                _record_applied(session, version, path.name)
                applied_count += 1
            log.info("neo4j migrations done", applied=applied_count)
            return 0
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(apply_all())
