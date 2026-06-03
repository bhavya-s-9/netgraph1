# Wiki Maintainer Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/wiki_maintainer.md

---

## Example 1 — Promotion (all gates pass)

### Input

```json
{
  "trigger": "situation.closed",
  "situation": {
    "id": "sit_001",
    "primary_device": "FRA-P-01",
    "fault_category": "Physical",
    "confidence_at_close": "HIGH",
    "verdict": "MATCH",
    "twin_reconverged_within_sla": true,
    "rollback_count": 0,
    "safety_override_count": 0,
    "vendor_mix": ["nokia_sros", "cisco_iosxr"]
  }
}
```

### Expected output (after tool calls to read existing pages and search patterns)

```json
{
  "tool_calls": [],
  "final_output": {
    "promotion_decision": "PROMOTED",
    "gate_failures": [],
    "pages_created": [
      "situations/2026-05-27_fra-p-01_fiber-cut.md"
    ],
    "pages_updated": [
      "nodes/FRA-P-01.md",
      "patterns/fiber-cut-tier1-backbone.md",
      "index.md",
      "log.md"
    ],
    "pattern": {
      "slug": "fiber-cut-tier1-backbone",
      "tier_before": "provisional",
      "tier_after": "verified",
      "reconfirmation_count": 3
    },
    "embeddings_updated": 4,
    "commit_message": "promote: sit_001 — fiber_cut on FRA-P-01\n\nverdict: MATCH\nconfidence_at_close: HIGH\ntier: verified\npattern: fiber-cut-tier1-backbone\n\nlinked_nodes: FRA-P-01, MUC-P-02\nlinked_pattern: patterns/fiber-cut-tier1-backbone.md",
    "log_entry": "## [2026-05-27T03:25:14Z] promoted | situations/2026-05-27_fra-p-01_fiber-cut.md (pattern: fiber-cut-tier1-backbone → verified)",
    "failures_log_entries": []
  }
}
```

---

## Example 2 — Gate failure (deferred)

### Input

```json
{
  "trigger": "situation.closed",
  "situation": {
    "id": "sit_002",
    "confidence_at_close": "MEDIUM",
    "verdict": "PARTIAL_MATCH",
    "rollback_count": 0,
    "safety_override_count": 0,
    "twin_reconverged_within_sla": true
  }
}
```

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "promotion_decision": "DEFERRED",
    "gate_failures": ["gate_confidence_low", "gate_verdict_mismatch"],
    "pages_created": [],
    "pages_updated": [],
    "pattern": null,
    "embeddings_updated": 0,
    "commit_message": "",
    "log_entry": "",
    "failures_log_entries": [
      {
        "reason": "gate_confidence_low",
        "subject": "sit_002",
        "details": "confidence_at_close=MEDIUM; gate requires HIGH"
      },
      {
        "reason": "gate_verdict_mismatch",
        "subject": "sit_002",
        "details": "verdict=PARTIAL_MATCH; gate requires MATCH or HUMAN_APPROVED"
      }
    ]
  }
}
```

---

## Example 3 — Weekly lint pass

```json
{
  "tool_calls": [],
  "final_output": {
    "promotion_decision": "LINT_PASS",
    "gate_failures": [],
    "pages_created": ["meta/failures-log.md (appended)"],
    "pages_updated": ["archive/patterns/old-pattern-slug.md (moved)"],
    "pattern": null,
    "embeddings_updated": 0,
    "commit_message": "lint: weekly pass 2026-06-01\n\ncontradictions_found: 0\norphans_archived: 2\ndecay_promotions: 1",
    "log_entry": "## [2026-06-01T02:15:00Z] lint | weekly pass — 2 orphans archived, 1 decay promotion",
    "failures_log_entries": [
      {
        "reason": "lint_orphan",
        "subject": "patterns/never-recurred-pattern.md",
        "details": "reconfirmation_count=1 since 2025-12-01; demoted provisional → archived"
      }
    ]
  }
}
```
