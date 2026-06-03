---
title: Cisco IOS-XE Interface Recovery
source_type: vendor_doc
applicable_vendors: [cisco_iosxe]
applicable_intents: [interface_reset]
fault_categories: [Physical, L2]
authoritative: medium
references:
  - "Cisco IOS XE Interface and Hardware Component Configuration Guide, Cisco IOS XE 17 § Configuring Interface Characteristics"
  - "Cisco IOS XE Network Management Configuration Guide § shutdown / no shutdown command reference"
---

# Cisco IOS-XE — Interface Recovery

## Bringing an interface back up

```
interface <name>
 no shutdown
end
```

For interfaces stuck in `err-disabled` state, the no-shutdown alone is insufficient — the platform must first clear the err-disable condition.

## err-disable causes

Common triggers:

- `bpduguard` — BPDU received on a port with BPDU Guard enabled (access port or PortFast)
- `storm-control` — broadcast / multicast / unicast storm exceeded threshold
- `link-flap` — interface flap count exceeded threshold within the configured window
- `pagp-flap` / `lacp-flap` — EtherChannel misconfiguration or partner flap
- `psecure-violation` — port-security MAC limit exceeded
- `udld` — UniDirectional Link Detection triggered

`show interfaces <name>` and `show errdisable recovery` reveal the cause.

## Manual recovery

```
interface <name>
 shutdown
 no shutdown
end
```

Cycles the interface; err-disable cleared at the up transition.

## Automatic recovery

```
errdisable recovery cause <reason>
errdisable recovery interval <seconds>
```

Defaults to 300s. Configurable per cause. Don't enable on causes that indicate a real attack (`bpduguard` on a port that legitimately should never see BPDUs is a security signal — auto-recovery hides it).

## When err-disable returns immediately

Diagnose the root cause before another recovery attempt:

- BPDU Guard on an uplink port — wrong port type configured (should be trunk, not access)
- Storm-control firing on a port carrying a legitimate broadcast-heavy application — raise the threshold or move the application
- Link-flap — physical-layer issue; check optics

## Operator actions

- `interface_reset <name>` — shutdown / no-shutdown cycle
- `clear_errdisable_recovery` — bulk recovery (use sparingly; equivalent to acknowledging all flagged ports)
