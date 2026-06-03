"""Steady-state soak harness.

Per `docs_netgraph/00-implementation_plan.md` Iter 1 exit criteria: "Sim
runs steady-state for one hour with no errors."

What it does:
- Bootstraps the sim in-memory (no DB writes)
- Drives counter drift (`step_all`) at the configured cadence
- Periodically snapshots the gNMI provider so the data plane is exercised
- Tracks ticks, samples, exceptions
- Exits 0 if no exception fired and the rate stayed within tolerance

Run for the full hour:
    python scripts/soak_steady_state.py --seconds 3600 --tick-interval 10

Smoke-run for CI (~30 seconds):
    python scripts/soak_steady_state.py --seconds 30 --tick-interval 5
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
import traceback
from dataclasses import dataclass, field

from src.common.logging import logger
from src.sim.bootstrap import bootstrap_sim
from src.sim.device_registry import get_registry
from src.sim.internal_truth import reset_broadcaster
from src.sim.scenarios.engine import reset_engine
from src.sim.telemetry.counters import step_all
from src.sim.telemetry.gnmi_provider import snapshot_all


@dataclass(slots=True)
class SoakReport:
    duration_s: float
    tick_interval_s: float
    expected_ticks: int
    actual_ticks: int = 0
    total_samples: int = 0
    gnmi_snapshots: int = 0
    exceptions: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        if self.exceptions:
            return False
        # Allow ±25% drift between expected and actual ticks (CI noise).
        lo = int(self.expected_ticks * 0.75)
        hi = int(self.expected_ticks * 1.25)
        return lo <= self.actual_ticks <= hi


async def run(seconds: float, tick_interval: float,
              gnmi_every: int = 6) -> SoakReport:
    log = logger.bind(process="sim", task="soak")
    expected = max(1, int(seconds // tick_interval))
    report = SoakReport(
        duration_s=seconds,
        tick_interval_s=tick_interval,
        expected_ticks=expected,
    )

    os.environ.setdefault("SIM_AUTOSTART", "0")
    os.environ.setdefault("SIM_EMITTER_ENABLED", "0")
    os.environ.setdefault("SIM_SKIP_DB_WRITES", "1")
    reset_engine()
    reset_broadcaster()
    bootstrap_sim(write_to_dbs=False)

    registry = get_registry()
    device_count = len(registry)
    log.info("soak: bootstrapped", devices=device_count,
             expected_ticks=expected)

    start = time.monotonic()
    deadline = start + seconds
    tick = 0
    while time.monotonic() < deadline:
        try:
            now = time.time()
            step_all(registry.all(), now_s=now)
            # Each device contributes 5 universal + N role counters; rough
            # sample count = devices * 6.
            report.total_samples += device_count * 6
            tick += 1
            report.actual_ticks = tick
            if tick % gnmi_every == 0:
                _ = snapshot_all()
                report.gnmi_snapshots += 1
        except Exception:
            report.exceptions.append(traceback.format_exc())
            log.exception("soak: tick failed", tick=tick)
            break

        sleep_for = min(tick_interval, deadline - time.monotonic())
        if sleep_for > 0:
            await asyncio.sleep(sleep_for)

    elapsed = time.monotonic() - start
    log.info(
        "soak: complete",
        elapsed_s=round(elapsed, 2),
        ticks=report.actual_ticks,
        samples=report.total_samples,
        gnmi_snapshots=report.gnmi_snapshots,
        exceptions=len(report.exceptions),
        passed=report.passed,
    )
    return report


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Sim steady-state soak harness")
    p.add_argument("--seconds", type=float, default=3600.0,
                   help="Total wall-clock duration. Default 3600 (1h).")
    p.add_argument("--tick-interval", type=float, default=10.0,
                   help="Seconds between counter-drift ticks. Default 10.")
    p.add_argument("--gnmi-every", type=int, default=6,
                   help="Take a gNMI snapshot every N ticks. Default 6.")
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    report = asyncio.run(run(
        seconds=args.seconds,
        tick_interval=args.tick_interval,
        gnmi_every=args.gnmi_every,
    ))
    print(
        f"soak result: passed={report.passed} "
        f"ticks={report.actual_ticks}/{report.expected_ticks} "
        f"samples={report.total_samples} "
        f"gnmi={report.gnmi_snapshots} "
        f"exceptions={len(report.exceptions)}"
    )
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
