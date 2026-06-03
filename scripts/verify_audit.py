"""Run the audit-chain verifier from the command line."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.audit.verifier import verify  # noqa: E402


def main() -> int:
    result = verify()
    print(
        json.dumps(
            {
                "ok": result.ok,
                "total_rows": result.total_rows,
                "first_break_at_seq": result.first_break_at_seq,
            },
            indent=2,
        )
    )
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
