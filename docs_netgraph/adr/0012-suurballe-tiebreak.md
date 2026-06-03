# ADR-0012 — Suurballe K=2 disjoint-path tie-breaking

**Status**: Accepted
**Date**: 2026-05-27

---

## Context

When generating service paths (primary + backup), Suurballe's algorithm with K=2 returns two edge-disjoint shortest paths. In many real topologies, multiple equal-cost disjoint pairs exist. Without a deterministic tie-break rule, repeated runs of the topology generator can produce non-identical paths from the same seed.

Reproducibility is a hard requirement (`SITES_HASH` and topology determinism tests in CI).

## Decision

Tie-break by **lexicographic sort of the path's hostname tuple**.

After Suurballe returns K=2 candidate path pairs, pick the pair where:

1. `min(primary, backup)` lexicographically — earlier hostname tuple wins
2. If still tied, compare by `max(primary, backup)`
3. If still tied, ensure deterministic dictionary iteration via Python 3.7+ ordered-dict semantics

Pseudocode:

```python
def suurballe_disjoint_paths(graph, src, dst, k=2) -> tuple[Path, Path | None]:
    candidates = suurballe_k(graph, src, dst, k)
    if len(candidates) < 2:
        return candidates[0], None

    # Sort by lexicographic tuple of (path1_hostnames, path2_hostnames)
    candidates.sort(key=lambda pair: (
        tuple(pair[0]),    # primary path hostnames
        tuple(pair[1])     # backup path hostnames
    ))

    chosen = candidates[0]
    primary, backup = chosen
    # Within the chosen pair, primary is the lexicographically smaller path
    if tuple(backup) < tuple(primary):
        primary, backup = backup, primary
    return primary, backup
```

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Random tie-break with PRNG seed | Adds another PRNG label; harder to reason about |
| Choose by lower path latency | Latency data not always available at generation time |
| Choose by lower number of high-vendor diversity | Adds vendor-counting complexity for marginal benefit |
| Leave non-deterministic | Breaks reproducibility — CI test fails |

## Consequences

Positive:
- Fully deterministic — `SITES_HASH` stable across runs
- Easy to verify in tests
- No dependency on additional context (latency, traffic data, vendor diversity)

Negative:
- May produce paths that aren't geographically optimal (lexicographic ordering ≠ geographic)
- Service path selection is not weighted by customer importance

The reference commercial product doesn't publish their tie-break rule — likely operator policy. Our default works for sim purposes; operators in production may overlay their own policy.

## Reversibility

Easy. Tie-break is a single function. Changing it regenerates topology (which is acceptable — operator runs `generate_manifest` with a flag).

## References

- `01-topology_algorithms.md` — service path assignment
- `01-bss_generator.md` — service generation
