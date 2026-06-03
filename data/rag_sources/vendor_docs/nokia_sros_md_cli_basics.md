---
title: Nokia SR-OS MD-CLI Basics
source_type: vendor_doc
applicable_vendors: [nokia_sros]
fault_categories: [universal]
authoritative: medium
references:
  - "Nokia 7750 SR OS Basic System Configuration Guide, Release 23.10.R1 § MD-CLI"
  - "Nokia 7750 SR OS MD-CLI User Guide, Release 23.10.R1 § Candidate Configuration and Commit"
---

# Nokia SR-OS — MD-CLI Basics

SR-OS supports two CLI flavours: **classic CLI** (the original imperative mode) and **MD-CLI** (Model-Driven CLI, the modern YANG-aligned mode). New SR-OS releases default to MD-CLI; both can coexist on the same node.

## Mode switching

```
//switch-cli classic
//switch-cli md
```

The `//` prefix executes a directive without entering the new mode permanently.

## Candidate vs running

MD-CLI uses **candidate** configurations — edits stage into a candidate region, then commit promotes them.

```
edit-config exclusive       # take exclusive edit lock
configure router interface "to-MUC" admin-state enable
commit                       # promote candidate → running
```

`edit-config private` allows non-blocking edits but commit fails if running diverged.

## Commit semantics

- `commit` — apply candidate; abort on validation failure
- `commit confirmed <seconds>` — auto-rollback if no follow-up `commit` within the window
- `discard` — drop candidate without applying

## Rollback

```
/admin rollback list                # show recent commits
/admin rollback now <rollback-id>   # restore to that snapshot
```

Rollbacks are themselves stored as new commits. History is linear.

## Differences from classic CLI

- MD-CLI is hierarchical and tab-completing on the YANG schema
- Classic CLI uses positional commands that map to legacy syntax
- Output structure differs — scripting against MD-CLI uses `display-config json` or `info` with structured filters

## Common operator pitfalls

- Forgetting `commit` in MD-CLI — edits live in candidate, traffic unaffected, easy to assume change took effect
- Mixing modes mid-session — confusing prompts; pick one and stick with it
- `commit confirmed` without scheduling the follow-up commit — auto-revert at end of window can surprise operators
