# Wiki Specification

The LLM-maintained knowledge base. Markdown files. Git-versioned. Embedded in pgvector for retrieval. This file specifies the git workflow, lint rules, seed content, failures log, and decay rules.

---

## Repository layout

The wiki lives at `wiki/` in the project root as a **separate git repository** initialised as a submodule:

```
project-root/
├── .gitmodules
├── wiki/              # → submodule
│   ├── .git/
│   ├── index.md
│   ├── log.md
│   ├── nodes/
│   ├── situations/
│   ├── patterns/
│   ├── faults/
│   ├── vendors/
│   ├── customers/
│   ├── runbooks/
│   └── meta/
```

Rationale: separates wiki commit history from code history. Lets operators clone wiki without the codebase. Submodule pinning keeps reproducibility.

`.gitmodules`:
```
[submodule "wiki"]
    path = wiki
    url = ./wiki-repo
```

Local-only mode: a bare repo at `wiki-repo/` initialised at first run. No remote required for development.

---

## Commit workflow

Wiki Maintainer Agent commits per promotion:

```
1. Check out wiki repo via gitpython
2. Generate or update markdown files
3. git add <changed files>
4. git commit -m "<message>" --author="wiki-maintainer <agent@netgraph.local>"
5. Audit: WIKI_COMMITTED with sha
```

Commit message template:

```
promote: <situation_id> — <fault_id> on <device>

verdict: MATCH
confidence_at_close: HIGH
tier: provisional
pattern: <pattern_slug>

linked_nodes: <hostname_list>
linked_pattern: <pattern_path>
```

For lint pass commits:

```
lint: weekly pass <ISO_DATE>

contradictions_found: <n>
orphans_archived: <n>
decay_promotions: <n>
```

No force-pushes. No history rewrites. Operators can manually `git revert` mistaken promotions; the revert itself becomes part of history.

---

## Seed content

### `wiki/index.md`

```markdown
# Wiki Index

Auto-maintained by Wiki Maintainer Agent. Hand edits welcome; will not be overwritten.

## Recent situations

(Populated by maintainer; newest at top, capped at 50)

## Patterns

### Verified
(Empty at first build)

### Provisional
(Empty at first build)

## Active nodes

(Populated as situations close on each node)

## Faults observed

(Populated per fault on first occurrence)

## Runbooks

- meta/schema.md
- meta/lint-rules.md
- meta/failures-log.md
```

### `wiki/log.md`

```markdown
# Wiki Log

Append-only event log. One line per Wiki Maintainer action.

Format:
## [<ISO8601>] <kind> | <subject>
```

Empty at first build.

### `wiki/meta/schema.md`

```markdown
# Wiki Schema Contract

Every page has YAML frontmatter with these fields:

| Field | Type | Required | Notes |
|---|---|---|---|
| type | enum | yes | node/situation/pattern/fault/vendor/customer/runbook |
| status | enum | situations only | NEW/PROMOTED/CLOSED/ESCALATED |
| confidence_at_close | enum | situations only | HIGH/MEDIUM/LOW |
| verdict | enum | situations only | MATCH/PARTIAL_MATCH/MISMATCH/UNVERIFIED/HUMAN_APPROVED |
| tier | enum | patterns only | provisional/verified/golden |
| linked_nodes | list[str] | optional | Hostnames |
| linked_situations | list[str] | optional | Situation IDs |
| linked_pattern | str | optional | Pattern slug |
| fault_type | str | optional | Fault catalogue ID |
| vendor_mix | list[str] | optional | Vendor IDs |
| created_at | iso8601 | yes |  |
| updated_at | iso8601 | yes |  |
| reconfirmation_count | int | patterns only | Times this pattern matched a new case |
| decay_score | float | patterns only | 0.0 fresh, 1.0 stale |
| human_approved | bool | optional | Set true if operator explicitly approved |
```

### `wiki/meta/lint-rules.md`

```markdown
# Lint Rules

The weekly lint pass detects and reports the following:

1. Contradictions between two pages claiming opposite outcomes for the same fault+device
2. Orphan pages (no inbound links)
3. Stale claims (decay_score >= 0.9)
4. Frontmatter schema violations
5. Broken wiki links
6. Pattern with reconfirmation_count = 0 older than 90 days
7. Duplicate situation pages for the same situation_id
8. Pattern claiming verified tier with fewer than 3 successful_resolutions

Each finding generates an entry in meta/failures-log.md and may produce a remediation commit (see Lint Pass section).
```

### `wiki/meta/failures-log.md`

```markdown
# Failures Log

Records situations that could not be promoted, and lint findings that require operator attention.

Format:
## [<ISO8601>] <reason> | <subject>
  details: <free-form>
  action: <auto-action-taken or none>
```

Empty at first build. Append-only.

---

## Lint pass

Runs on `tick.weekly` (Sundays 02:00 UTC). Procedure:

```
1. Load all pages, parse frontmatter
2. Build inbound-link index
3. For each rule:
     run rule → list of findings
4. For each finding:
     write entry to meta/failures-log.md
     apply auto-remediation if rule allows
5. If any changes: commit "lint: weekly pass <date>"
```

Auto-remediation per rule:

| Rule | Action |
|---|---|
| Contradictions | None — log only; operator must resolve via UI |
| Orphan pages | If type=situation and age>180d → move to `archive/situations/` |
| Stale claims | If decay_score >= 0.9 → demote tier or archive |
| Schema violations | Log only; never auto-edit frontmatter |
| Broken wiki links | Log only |
| Patterns reconfirmation_count=0 older than 90d | Demote tier provisional → archive |
| Duplicate situation pages | Log + leave latest, archive duplicates |
| Verified tier with too few resolutions | Demote to provisional |

---

## Decay score

```python
def update_decay(page: Pattern, this_week_used_count: int) -> float:
    if this_week_used_count > 0:
        # used → freshen
        return max(0.0, page.decay_score - 0.05)
    else:
        # unused → age
        return min(1.0, page.decay_score + 0.02)
```

Tier transitions based on decay:

| Decay score | Action |
|---|---|
| `< 0.7` | Tier unchanged |
| `0.7–0.9` | Demote verified → provisional |
| `>= 0.9` | Archive (move to `archive/patterns/`) |

`this_week_used_count` derived from audit log: count of `WIKI_RETRIEVED` events whose result included this pattern.

---

## Reconfirmation count

When a NEW Situation closes with `verdict=MATCH` and retrieval previously surfaced an existing pattern:

```
pattern.reconfirmation_count += 1
pattern.updated_at = now
if pattern.tier == "provisional" and pattern.reconfirmation_count >= 3:
    pattern.tier = "verified"
```

If reconfirmation matched but the new case's primary device differs:
```
pattern.linked_nodes.append(new_device)
```

If reconfirmation matched but the new case's resolution intent differs:
```
log to failures-log.md with reason "pattern divergence — different intent worked"
do NOT auto-update pattern; flag for operator review
```

---

## Promotion algorithm

```python
def maybe_promote(situation):
    if not is_promotable(situation):
        failures_log.append(situation, reason="gate failed: " + which_gate(situation))
        return

    # 1. Update node pages for every device touched
    for device in situation.touched_devices:
        upsert_node_page(device, situation)

    # 2. Write or update situation page
    sit_path = f"situations/{situation.detected_at.date()}_{slugify(situation.headline)}.md"
    write_situation_page(sit_path, situation)

    # 3. Find or create pattern
    pattern = find_matching_pattern(situation)
    if pattern is None:
        pattern = create_pattern(situation)
    else:
        pattern.reconfirmation_count += 1
        maybe_promote_tier(pattern)
    upsert_pattern_page(pattern)

    # 4. Update index.md, log.md
    update_index(...)
    append_log(...)

    # 5. Embed all touched pages
    for page in touched_pages:
        embedding = tvec.encode(page.body)
        upsert_embedding(page.id, embedding)

    # 6. Commit
    git_commit("promote: ...")
```

`is_promotable` per the gate in `algorithm_notes.md`.

---

## Pattern matching

A pattern matches a new situation when:

```python
def matches(pattern, situation) -> bool:
    if pattern.fault_type != situation.fault_category:  # category, not catalogue id
        return False
    if not overlap(pattern.vendor_mix, situation.vendor_mix):
        return False
    # symptom similarity via embedding cosine
    sim = cosine(pattern.embedding, situation.embedding)
    return sim >= 0.85
```

Threshold tunable via `WIKI_PATTERN_MATCH_THRESHOLD` (default 0.85).

---

## Failure paths logged to `failures-log.md`

| Reason | Trigger |
|---|---|
| `gate_confidence_low` | Closed with confidence != HIGH |
| `gate_verdict_mismatch` | verdict != MATCH and != HUMAN_APPROVED |
| `gate_rollback_present` | rollback_count > 0 |
| `gate_safety_override` | safety_override_count > 0 |
| `gate_twin_not_reconverged` | confirmation poll timed out |
| `gate_commands_invalid` | any napi_action.graded_status != VALID |
| `lint_contradiction` | weekly lint detected contradiction |
| `lint_orphan` | weekly lint found orphan page |
| `pattern_divergence` | matched pattern but different intent succeeded |

---

## Operator override

Operator can mark a Situation `HUMAN_APPROVED` via UI:

```
POST /reasoning/situations/{id}/human-approve
Body: { reason: str }
```

Effect:

1. Updates `situations.verdict = "HUMAN_APPROVED"`
2. Wiki Maintainer treats as promotable (overrides verdict gate but NOT safety/rollback gates)
3. Audit: `HUMAN_APPROVAL` event
4. Page frontmatter: `human_approved: true`

---

## Golden tier

`golden` tier is set only via explicit operator action:

```
POST /wiki/patterns/{slug}/promote-golden
Body: { reason: str }
```

Golden patterns:
- Never demoted by decay
- Highlighted in retrieval results
- Embedded with bonus weight (cosine boost +0.05)

---

## Retrieval surface

```
POST /wiki/retrieve
Body:
  {
    "query": "BGP session flapping on backbone P router",
    "k": 5,
    "filters": {
      "page_kind": ["situation", "pattern"],
      "vendor_mix": ["cisco_iosxr", "nokia_sros"],
      "tier": ["verified", "golden"]
    }
  }
Response:
  [
    { "page_path": "patterns/bgp-flap-route-churn.md", "title": "...", "tier": "verified", "distance": 0.12 },
    ...
  ]
```

`tvec.encode(query)` → pgvector `<=>` cosine → top-K. Filters applied via SQL WHERE before vector search where possible.

---

## Embedding refresh

When a page's body changes:

```python
new_hash = sha256(page.body)
if new_hash != wiki_embeddings.content_hash:
    embedding = tvec.encode(page.body_for_embedding())
    upsert_embedding(page.id, embedding, content_hash=new_hash)
```

`body_for_embedding()` concatenates: frontmatter fault_type + linked_nodes + vendor_mix + first 500 chars of body. Reduces noise from boilerplate.

---

## Git repository hygiene

- `wiki/.gitignore` excludes `.DS_Store`, `*.bak`
- Commits signed only if operator configures local git signing key; otherwise unsigned
- Branch model: single `main` branch; no feature branches in wiki repo
- Merge model: linear; no merges (only fast-forward commits)
- Conflict resolution: if external edit conflicts with maintainer auto-commit, maintainer aborts the commit, logs to failures-log, alerts operator
