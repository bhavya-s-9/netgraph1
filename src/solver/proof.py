"""Proof object — every solver function returns a numeric result *and* a Proof
explaining how it got there.

Round-5 Phase 2 exit criterion: "Each function emits a structured proof
object alongside the numeric result." The Trust Panel + audit chain
consume this; agents cite it.

Audit gap fixes (post-Phase-2):
  #36 — every sealed Proof carries a SHA-256 `proof_hash` of its canonical
        JSON, and may carry `previous_proof_hash` so a chain can be
        verified after the fact. Tampering is detectable.
  #37 — `prediction_id` lets Phase 5 join "solver said X" with "reality
        showed Y" to measure drift. Cheap to attach now, painful to
        retrofit once agents are emitting Proofs.
  #40 — `trace_id` is stamped from `src.common.tracing.get()` on construction,
        so every Proof can be correlated with the request that spawned it.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.common import tracing


@dataclass(frozen=True, slots=True)
class Assumption:
    name: str
    value: Any
    rationale: str | None = None


@dataclass
class Proof:
    function: str
    proof_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    inputs: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    assumptions: list[Assumption] = field(default_factory=list)
    explanations: list[str] = field(default_factory=list)
    topology_hash: str | None = None
    # Zero-vs-unknown audit: the state hashes let a future run replay the
    # exact same view/book/traffic the solver saw. Missing hashes indicate
    # the caller didn't stamp them — treated as "unknown provenance", not
    # as "empty state".
    capacity_snapshot_hash: str | None = None
    traffic_state_hash: str | None = None
    # Active simulated fault cuts at solver time. Tuple of link_ids that
    # were EXCLUDED from the topology view — separate from topology_hash
    # so consumers can display "solver ran with N active cuts" without
    # having to hash-diff two views.
    active_faults: tuple[str, ...] = ()
    # Audit #40 — request-correlation id from src.common.tracing context.
    trace_id: str | None = field(default_factory=tracing.get)
    # Audit #37 — Phase 5 Trust Panel drift tracking.
    prediction_id: str | None = None
    # Audit #36 — chain support. `proof_hash` is computed by `seal()`; the
    # previous proof's hash can be passed in to build a verifiable chain.
    previous_proof_hash: str | None = None
    proof_hash: str | None = None

    def add_assumption(self, name: str, value: Any, rationale: str | None = None) -> None:
        self.assumptions.append(Assumption(name=name, value=value, rationale=rationale))

    def add_explanation(self, line: str) -> None:
        self.explanations.append(line)

    def with_metrics(self, **kv: Any) -> Proof:
        self.metrics.update(kv)
        return self

    def with_prediction_id(self, prediction_id: str) -> Proof:
        self.prediction_id = prediction_id
        return self

    def chain_after(self, previous_proof_hash: str | None) -> Proof:
        self.previous_proof_hash = previous_proof_hash
        return self

    def stamp_provenance(
        self,
        *,
        topology_hash: str | None = None,
        capacity_snapshot_hash: str | None = None,
        traffic_state_hash: str | None = None,
        active_faults: tuple[str, ...] | None = None,
    ) -> Proof:
        """Fluent setter for the four provenance fields the audit added.

        Call this INSIDE a `new_proof(...)` context, before returning to
        the caller — the seal-on-exit will include them in the proof_hash.
        """
        if topology_hash is not None:
            self.topology_hash = topology_hash
        if capacity_snapshot_hash is not None:
            self.capacity_snapshot_hash = capacity_snapshot_hash
        if traffic_state_hash is not None:
            self.traffic_state_hash = traffic_state_hash
        if active_faults is not None:
            self.active_faults = tuple(active_faults)
        return self

    def _canonical_payload(self) -> dict[str, Any]:
        """Fields that contribute to `proof_hash`. Excludes `proof_hash` itself
        (chicken-and-egg) and `generated_at` (would re-hash on every dump)."""
        return {
            "proof_id": self.proof_id,
            "function": self.function,
            "trace_id": self.trace_id,
            "prediction_id": self.prediction_id,
            "topology_hash": self.topology_hash,
            "capacity_snapshot_hash": self.capacity_snapshot_hash,
            "traffic_state_hash": self.traffic_state_hash,
            "active_faults": list(self.active_faults),
            "previous_proof_hash": self.previous_proof_hash,
            "inputs": self.inputs,
            "result": self.result,
            "metrics": self.metrics,
            "assumptions": [
                {"name": a.name, "value": a.value, "rationale": a.rationale}
                for a in self.assumptions
            ],
            "explanations": list(self.explanations),
        }

    def compute_hash(self) -> str:
        """SHA-256 of the canonical JSON. Deterministic given the same content."""
        blob = json.dumps(
            self._canonical_payload(),
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def seal(self) -> str:
        """Compute + stamp `proof_hash`. Idempotent (recomputing on the same
        content returns the same hash). After seal, modifying any field
        invalidates the hash; call `seal()` again to refresh."""
        self.proof_hash = self.compute_hash()
        return self.proof_hash

    def verify(self) -> bool:
        """True if `proof_hash` matches the current content. Detects tampering."""
        if self.proof_hash is None:
            return False
        return self.proof_hash == self.compute_hash()

    def to_dict(self) -> dict[str, Any]:
        if self.proof_hash is None:
            self.seal()
        return {
            "proof_id": self.proof_id,
            "function": self.function,
            "generated_at": self.generated_at.isoformat(),
            "trace_id": self.trace_id,
            "prediction_id": self.prediction_id,
            "topology_hash": self.topology_hash,
            "capacity_snapshot_hash": self.capacity_snapshot_hash,
            "traffic_state_hash": self.traffic_state_hash,
            "active_faults": list(self.active_faults),
            "previous_proof_hash": self.previous_proof_hash,
            "proof_hash": self.proof_hash,
            "inputs": self.inputs,
            "result": self.result,
            "metrics": self.metrics,
            "assumptions": [
                {"name": a.name, "value": a.value, "rationale": a.rationale}
                for a in self.assumptions
            ],
            "explanations": list(self.explanations),
        }


@dataclass
class _StopwatchCtx:
    proof: Proof
    started: float

    def __enter__(self) -> Proof:
        return self.proof

    def __exit__(self, exc_type, exc, tb) -> None:
        elapsed_ms = round((time.perf_counter() - self.started) * 1000, 3)
        self.proof.metrics.setdefault("latency_ms", elapsed_ms)
        # Always seal on context exit so callers receive a hash-stamped Proof.
        self.proof.seal()


def new(
    function: str,
    inputs: dict[str, Any] | None = None,
    *,
    prediction_id: str | None = None,
    previous_proof_hash: str | None = None,
) -> _StopwatchCtx:
    """Open a Proof context — auto-records `latency_ms` and seals on exit."""
    proof = Proof(
        function=function,
        inputs=inputs or {},
        prediction_id=prediction_id,
        previous_proof_hash=previous_proof_hash,
    )
    return _StopwatchCtx(proof=proof, started=time.perf_counter())
