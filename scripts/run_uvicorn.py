"""Uvicorn launcher that forces SelectorEventLoop on Windows.

Why this exists: uvicorn hardcodes `asyncio.ProactorEventLoop` on
Windows in `uvicorn/loops/asyncio.py:asyncio_loop_factory` — it
**ignores** `asyncio.set_event_loop_policy()`. That breaks psycopg's
async pool (Twin / NAPI) because psycopg refuses to run on
ProactorEventLoop.

This script patches uvicorn's loop factory to return `SelectorEventLoop`
**before** uvicorn imports its config module, then hands off to the
normal uvicorn CLI.

Usage:
    python scripts/run_uvicorn.py src.twin.main:app --host 127.0.0.1 --port 8003

`start.py` and `run.ps1` use this launcher for every backend on Windows;
on macOS and Linux it's a transparent pass-through.
"""

from __future__ import annotations

import asyncio
import sys


def _patch_uvicorn_for_selector_loop() -> None:
    """Force uvicorn to build a SelectorEventLoop on Windows.

    Must run BEFORE `import uvicorn.config` — once uvicorn has loaded
    its loop module, the factory binding is captured and patching is
    too late.
    """
    if sys.platform != "win32":
        return

    # Belt: set the global policy too. Cheap, no harm if redundant.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    # Suspenders: replace uvicorn's hardcoded ProactorEventLoop factory.
    import uvicorn.loops.asyncio as _uvasyncio

    def _selector_factory(use_subprocess: bool = False):  # noqa: ANN202
        # On Windows, `asyncio.SelectorEventLoop` resolves to
        # `_WindowsSelectorEventLoop`. Returning the class (not an
        # instance) matches uvicorn's contract for `asyncio.new_event_loop`.
        return asyncio.SelectorEventLoop

    _uvasyncio.asyncio_loop_factory = _selector_factory


def main() -> None:
    _patch_uvicorn_for_selector_loop()
    # Import uvicorn AFTER the patch — uvicorn.main imports config
    # which imports the loops module, capturing the factory binding.
    from uvicorn.main import main as uvicorn_main

    # Hand off the remaining argv to uvicorn's CLI entry.
    sys.argv = [sys.argv[0], *sys.argv[1:]]
    uvicorn_main()


if __name__ == "__main__":
    main()
