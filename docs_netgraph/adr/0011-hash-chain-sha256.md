# ADR-0011 — Hash chain crypto

**Status**: Accepted
**Date**: 2026-05-27

---

## Context

The audit chain requires tamper evidence. The crypto choice determines security properties, performance, and operational complexity. The reference commercial system describes "audit-ready governance" without naming the specific algorithm — industry norm for audit logs is SHA-256.

## Decision

Hash chain uses **SHA-256** over canonical JSON serialisation. Inputs concatenated in fixed order:

```
material = previous_hash + "|" + seq + "|" + event_type + "|" + situation_id_or_empty + "|" + agent_or_empty + "|" + actor_or_empty + "|" + canonical_json(payload) + "|" + recorded_at_iso
this_hash = sha256_hex(material.utf8)
```

- Canonical JSON: sorted keys, no extraneous whitespace
- Genesis row: `previous_hash = '0' * 64`
- No HMAC signing in v1 (no secret key to manage)
- No external anchoring (no daily root commitment to external repo) in v1
- Optional daily root: implement when external attestation needed

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| HMAC-SHA-256 with secret key | Requires secret key management; adds operational complexity without proportional gain for v1 |
| BLAKE3 | Faster but less ubiquitous tooling; SHA-256 well-supported everywhere |
| Merkle tree | Overkill at our scale; useful only when partial proofs needed |
| Blockchain anchoring | Wrong tool for this problem; defer |
| No chain | Loses tamper evidence; non-negotiable telecom audit requirement |

## Consequences

Positive:
- SHA-256 is well-understood, ubiquitous, FIPS-approved
- Pure-stdlib in Python (hashlib); no external crypto deps for the core chain
- Tamper evidence at trivial cost
- Verifier walks the chain in milliseconds per thousand rows

Negative:
- Without HMAC, an attacker with write access to the audit DB can theoretically rewrite the chain (overwrite all rows starting from any point). Mitigation: append-only OS permissions on the SQLite file; single-writer process boundary
- No cryptographic non-repudiation — chain confirms order/integrity but not authorship

## Future evolution

- Add HMAC with daily-rotating key once secret-management infrastructure exists
- Anchor daily root hash to an external commitment (e.g. public git repo, Trillian log) when regulatory requirement appears
- Migrate to a Merkle tree if partial-proof verification becomes needed (e.g. share audit slice with auditor without exposing full log)

## Reversibility

Easy to add HMAC later (new column, populated for new rows). Hard to remove the chain entirely once in use.

## References

- `04-schema_addenda.md` — table schema
- `06-algorithm_notes.md` — verifier implementation
