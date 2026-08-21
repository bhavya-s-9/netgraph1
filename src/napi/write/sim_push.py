"""Sim push driver — applies rendered bundles to an in-memory device-state
store. v3 swap is `NSODriver.push(...)` / `vManageDriver.push(...)`; both
honour the same contract: per-device commit-or-fail, no half-applied state.

Each device-state record holds an append-only `applied_bundles` list. The
test or scenario can inspect it to confirm what was pushed. A failure
injector keyed by hostname lets tests force a push to fail mid-flight so
the executor's rollback path can be exercised.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from src.napi.write.renderer import RenderedBundle

ApplyStatus = Literal["applied", "failed", "skipped"]


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Per-bundle apply outcome. `skipped` means we did not attempt this
    bundle because a prior bundle failed — surfaced explicitly so the
    executor's per-device summary doesn't quietly omit downstream hosts."""
    bundle: RenderedBundle
    status: ApplyStatus
    error: str | None = None


@dataclass(frozen=True, slots=True)
class AppliedBundle:
    bundle: RenderedBundle
    applied_at: datetime
    push_id: str


@dataclass(frozen=True, slots=True)
class DeviceState:
    hostname: str
    vendor: str
    applied_bundles: tuple[AppliedBundle, ...]
    last_applied_at: datetime | None


@dataclass
class SimPushDriver:
    _state: dict[str, DeviceState] = field(default_factory=dict)
    _failure_injector: dict[str, str] = field(default_factory=dict)
    # Multi-vendor push order: egress first, ingress last. v2 uses lexical
    # hostname; v3 will look up site_metadata.role.

    def apply(
        self, bundles: list[RenderedBundle], *, push_id: str,
    ) -> list[ApplyResult]:
        """Apply each bundle in order, stopping on first failure. Returns a
        result for EVERY bundle: status `applied`, `failed`, or `skipped`
        (un-attempted because a prior bundle failed). The executor uses the
        skipped list to know which hosts are NOT touched yet — important
        for the rollback decision (no point inverting a no-op)."""
        out: list[ApplyResult] = []
        halted = False
        for bundle in bundles:
            if halted:
                out.append(ApplyResult(bundle=bundle, status="skipped",
                                        error="prior bundle failed"))
                continue
            err = self._failure_injector.get(bundle.hostname)
            if err:
                out.append(ApplyResult(bundle=bundle, status="failed", error=err))
                halted = True
                continue
            now = datetime.now(UTC)
            cur = self._state.get(bundle.hostname)
            applied = AppliedBundle(bundle=bundle, applied_at=now, push_id=push_id)
            if cur is None:
                self._state[bundle.hostname] = DeviceState(
                    hostname=bundle.hostname,
                    vendor=bundle.vendor,
                    applied_bundles=(applied,),
                    last_applied_at=now,
                )
            else:
                self._state[bundle.hostname] = DeviceState(
                    hostname=cur.hostname,
                    vendor=cur.vendor,
                    applied_bundles=cur.applied_bundles + (applied,),
                    last_applied_at=now,
                )
            out.append(ApplyResult(bundle=bundle, status="applied"))
        return out

    def get(self, hostname: str) -> DeviceState | None:
        return self._state.get(hostname)

    def applied_count(self, hostname: str) -> int:
        st = self._state.get(hostname)
        return len(st.applied_bundles) if st else 0

    def applied_for_push(self, push_id: str) -> list[AppliedBundle]:
        out: list[AppliedBundle] = []
        for st in self._state.values():
            for ab in st.applied_bundles:
                if ab.push_id == push_id:
                    out.append(ab)
        return out

    def inject_failure(self, hostname: str, reason: str) -> None:
        """Force the next `apply` that touches `hostname` to fail with
        `reason`. Used by tests; clear with `clear_failure_injection`."""
        self._failure_injector[hostname] = reason

    def clear_failure_injection(self, hostname: str | None = None) -> None:
        if hostname is None:
            self._failure_injector.clear()
        else:
            self._failure_injector.pop(hostname, None)

    def reset(self) -> None:
        self._state.clear()
        self._failure_injector.clear()


_DRIVER = SimPushDriver()


def driver() -> SimPushDriver:
    return _DRIVER
