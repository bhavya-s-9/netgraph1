"""Emit `data/fault_catalogue.json` from the Python catalogue + lint.

Per `docs_netgraph/02-fault_catalogue_spec.md`. Run before sharing the
catalogue with external consumers (Ingest in another language, demo tools,
etc.). The runtime sim does not read this JSON — it imports the Python
loader directly — so this script's output is purely for export."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.common.logging import configure_logging, logger  # noqa: E402
from src.sim.scenarios.loader import load_catalogue  # noqa: E402


def main() -> int:
    configure_logging("catalogue_gen")
    parser = argparse.ArgumentParser(description="emit fault catalogue JSON")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "data" / "fault_catalogue.json",
    )
    parser.add_argument(
        "--lint-only",
        action="store_true",
        help="validate the catalogue without writing the JSON",
    )
    args = parser.parse_args()

    log = logger.bind(process="catalogue_gen")
    cat = load_catalogue()
    log.info("catalogue valid", version=cat.version, faults=len(cat.faults))

    if args.lint_only:
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = cat.model_dump(mode="json")
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    log.info("catalogue written", path=str(args.output), bytes=args.output.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
