"""Sim-as-grader.

Per `00-implementation_plan.md` Iter 5 deliverable + Iter 5 decision #3
(strict verification). Accepts a (vendor, intent, commands) bundle and:

1. Parses each command against the vendor's CLI grammar regex.
2. Verifies the command sequence matches the intent's required pattern.
3. Applies state mutations to the device registry (oper_status flips,
   admin_status flips, metric updates).
4. Returns a structured result the NAPI driver consumes.

Real CLI semantics; no hand-waving. Required-sequence tables live in
`_INTENT_SEQUENCES` keyed by `(intent, vendor)`. Adding new intents:
extend the table here AND the vendor templates already in
`src/napi/templates/{vendor}.yaml`.

Iter 5 deep-gap A (2026-06-01) — Segment Routing intents land via the
flexible anchor matcher (`_INTENT_SR_ANCHORS`). SR command sequences are
inherently variable: a single `apply_sr_policy` for a 3-hop path renders
more `index ... mpls label` lines than a 2-hop path, and `binding-sid`
is optional. To validate without painting the grader into a corner, SR
intents use anchor matching: the grader requires the listed grammar
keys to appear *in order* in the parsed command list, tolerating
unmatched submode-helper lines (e.g. `traffic-eng` after
`segment-routing`, bare `exit`s, bare `candidate-paths`) that NAPI
templates render but the SR grammar regex doesn't cover. The four SR
intents (apply_sr_policy / remove_sr_policy / change_flex_algo_membership
/ re_signal_sr_path) hit every SR-capable vendor — cisco_iosxr,
nokia_sros, juniper_junos — using each vendor's
``<vendor>_sr_grammar.yaml`` (loaded via Iter 5 deep-gap C).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from src.sim.device_registry import Device, get_registry
from src.sim.vendors import get_vendor_model


@dataclass(slots=True)
class GraderResult:
    accepted: bool
    graded: str               # "VALID" or "INVALID"
    intent: str
    vendor: str
    device: str
    matched_steps: list[str] = field(default_factory=list)
    unmatched_commands: list[str] = field(default_factory=list)
    reason: str | None = None
    applied_changes: list[dict[str, Any]] = field(default_factory=list)


# Required command-grammar key sequence per (intent, vendor). Keys map to
# the grammar entries declared on each vendor model.
_INTENT_SEQUENCES: dict[tuple[str, str], list[str]] = {
    ("interface_reset", "cisco_iosxe"): [
        "enter_config", "enter_interface",
        "interface_shutdown", "interface_no_shutdown", "end_config",
    ],
    ("interface_shutdown", "cisco_iosxe"): [
        "enter_config", "enter_interface", "interface_shutdown", "end_config",
    ],
    ("interface_unshutdown", "cisco_iosxe"): [
        "enter_config", "enter_interface", "interface_no_shutdown", "end_config",
    ],
    ("interface_shutdown", "cisco_iosxr"): [
        "enter_config", "enter_interface", "shutdown", "commit",
    ],
    ("interface_unshutdown", "cisco_iosxr"): [
        "enter_config", "enter_interface", "no_shutdown", "commit",
    ],
    ("interface_shutdown", "nokia_sros"): [
        "edit_config", "configure_router_interface_shutdown", "commit",
    ],
    ("interface_unshutdown", "nokia_sros"): [
        "edit_config", "configure_router_interface_no_shutdown", "commit",
    ],
    ("interface_shutdown", "juniper_junos"): [
        "configure_exclusive", "set_interface_disable", "commit",
    ],
    ("interface_unshutdown", "juniper_junos"): [
        "configure_exclusive", "delete_interface_disable", "commit",
    ],
    ("interface_shutdown", "huawei_vrp"): [
        "enter_system_view", "enter_interface", "shutdown", "quit",
    ],
    ("interface_unshutdown", "huawei_vrp"): [
        "enter_system_view", "enter_interface", "undo_shutdown", "quit",
    ],
    # BGP soft-reset (single-line on Cisco IOS-XE)
    ("clear_bgp_neighbor", "cisco_iosxe"): ["bgp_clear"],
    # 5G overload control on Ericsson
    ("enable_amf_overload_control", "ericsson"): [
        "config_terminal", "amf_overload_control_enable", "commit",
    ],
    ("clear_amf_overload_control", "ericsson"): [
        "config_terminal", "amf_overload_control_disable", "commit",
    ],
}


# ----- Segment Routing intents — flexible anchor matcher --------------------
# Per Iter 5 deep-gap A (2026-06-01). Each entry is a list of
# `_SrAnchor(grammar_key, cardinality)` items. The grader walks the parsed
# stream left-to-right and requires each anchor to appear in order with
# the declared cardinality, tolerating other (non-anchor) lines that
# match grammar AND lines that don't match grammar at all (submode
# helpers that NAPI emits but the SR grammar regex doesn't cover).

SrCardinality = Literal["once", "optional", "at_least_one", "many"]


@dataclass(frozen=True, slots=True)
class _SrAnchor:
    """Required grammar key + cardinality for an SR-intent anchor."""

    grammar_key: str
    cardinality: SrCardinality = "once"


# (intent, vendor) → ordered anchor list.
#
# Anchors track the *minimum* grammar keys that must appear, in order,
# in the rendered NAPI template — sourced from `src/napi/templates/
# {cisco_iosxr,nokia_sros,juniper_junos}.yaml`. The grammar keys
# themselves come from each vendor's `_sr_grammar.yaml`.
_INTENT_SR_ANCHORS: dict[tuple[str, str], list[_SrAnchor]] = {
    # ---- cisco_iosxr ----
    ("apply_sr_policy", "cisco_iosxr"): [
        _SrAnchor("enter_sr_global"),
        _SrAnchor("sr_segment_list_define"),
        _SrAnchor("sr_segment_list_index_mpls", "at_least_one"),
        _SrAnchor("sr_policy_color_endpoint"),
        _SrAnchor("sr_policy_explicit_segment_list"),
        _SrAnchor("sr_policy_binding_sid", "optional"),
        _SrAnchor("commit"),
    ],
    ("remove_sr_policy", "cisco_iosxr"): [
        _SrAnchor("no_sr_policy"),
        _SrAnchor("commit"),
    ],
    ("change_flex_algo_membership", "cisco_iosxr"): [
        _SrAnchor("commit"),
    ],
    ("re_signal_sr_path", "cisco_iosxr"): [
        _SrAnchor("sr_policy_reoptimize"),
    ],

    # ---- nokia_sros ----
    ("apply_sr_policy", "nokia_sros"): [
        _SrAnchor("sr_segment_list_define"),
        _SrAnchor("sr_segment_list_hop_mpls", "at_least_one"),
        _SrAnchor("sr_policy_static_define"),
        _SrAnchor("sr_policy_color_endpoint"),
        _SrAnchor("sr_policy_segment_list"),
        _SrAnchor("sr_policy_binding_sid", "optional"),
        _SrAnchor("commit"),
    ],
    ("remove_sr_policy", "nokia_sros"): [
        _SrAnchor("no_sr_policy_static"),
        _SrAnchor("commit"),
    ],
    ("change_flex_algo_membership", "nokia_sros"): [
        _SrAnchor("flex_algo_definition"),
        _SrAnchor("commit"),
    ],
    ("re_signal_sr_path", "nokia_sros"): [
        _SrAnchor("sr_policy_resignal"),
    ],

    # ---- juniper_junos ----
    ("apply_sr_policy", "juniper_junos"): [
        _SrAnchor("spring_segment_list_define", "at_least_one"),
        _SrAnchor("spring_te_color"),
        _SrAnchor("spring_te_endpoint"),
        _SrAnchor("spring_te_primary_segment_list"),
        _SrAnchor("spring_te_binding_sid", "optional"),
        _SrAnchor("commit"),
    ],
    ("remove_sr_policy", "juniper_junos"): [
        _SrAnchor("delete_spring_te_path"),
        _SrAnchor("commit"),
    ],
    ("change_flex_algo_membership", "juniper_junos"): [
        _SrAnchor("isis_flex_algo_participate"),
        _SrAnchor("commit"),
    ],
    ("re_signal_sr_path", "juniper_junos"): [
        _SrAnchor("spring_te_resignal"),
    ],
}


def _consume_anchor(
    parsed: list[tuple[str, dict[str, str]]],
    idx: int,
    anchor: _SrAnchor,
) -> int:
    """Advance ``idx`` past the lines that satisfy ``anchor``. Returns the
    new index, or -1 if the anchor's cardinality requirement is unmet.

    Non-anchor lines may sit BETWEEN anchors — they're skipped during the
    search for the next required key. This is what tolerates submode
    helpers (bare ``exit``, ``traffic-eng``, etc.)."""
    n = len(parsed)
    # Skip non-anchor lines until we find the key (or run out).
    while idx < n and parsed[idx][0] != anchor.grammar_key:
        idx += 1
    found_first = idx < n and parsed[idx][0] == anchor.grammar_key
    if not found_first:
        if anchor.cardinality in ("optional", "many"):
            # OK — zero matches allowed; return current position to continue scan.
            return idx
        return -1
    # Consume contiguous extra matches if cardinality allows.
    if anchor.cardinality in ("at_least_one", "many"):
        while idx + 1 < n and parsed[idx + 1][0] == anchor.grammar_key:
            idx += 1
    return idx + 1


def _matches_sr_anchors(
    parsed: list[tuple[str, dict[str, str]]],
    anchors: list[_SrAnchor],
) -> tuple[bool, list[str]]:
    """Greedy in-order anchor matcher. Returns (ok, matched_keys)."""
    idx = 0
    matched: list[str] = []
    for anchor in anchors:
        new_idx = _consume_anchor(parsed, idx, anchor)
        if new_idx < 0:
            return False, matched
        # Record what we consumed.
        if new_idx > idx and idx < len(parsed):
            for k in range(idx, new_idx):
                if k < len(parsed) and parsed[k][0] == anchor.grammar_key:
                    matched.append(parsed[k][0])
        idx = max(idx, new_idx)
    return True, matched


def _apply_sr_state(
    intent: str,
    device: Device,
    parsed: list[tuple[str, dict[str, str]]],
) -> list[dict[str, Any]]:
    """Mutate the device's running_config to reflect the SR intent.

    Stores under ``device.running_config["sr_policies"]`` (dict keyed by
    policy_name) + ``device.running_config["flex_algo"]`` (dict keyed by
    plane id). Sim-only — northbound view is rebuilt from running_config
    via the existing public-view path."""
    changes: list[dict[str, Any]] = []
    caps_by_key: dict[str, dict[str, str]] = {}
    for key, caps in parsed:
        # Last-write wins per key (most SR policy fields appear once).
        caps_by_key[key] = caps

    if intent == "apply_sr_policy":
        sr_book = device.running_config.setdefault("sr_policies", {})
        # Pull policy name from any of the keys that capture it. Cisco
        # IOS-XR templates render the bare `policy NAME` line *inside*
        # the segment-routing/traffic-eng submode — the grammar's
        # `sr_policy_define` pattern is the fully-qualified form, so on
        # cisco we instead derive policy_name from the SL name by
        # stripping the `-SL` suffix the template imposes.
        sl_name = (
            caps_by_key.get("sr_segment_list_define", {}).get("segment_list")
            or caps_by_key.get("sr_policy_explicit_segment_list", {}).get("segment_list")
            or caps_by_key.get("sr_policy_segment_list", {}).get("segment_list")
        )
        derived_from_sl = (
            sl_name.removesuffix("-SL") if sl_name and sl_name.endswith("-SL") else None
        )
        policy_name = (
            caps_by_key.get("sr_policy_define", {}).get("policy_name")
            or caps_by_key.get("sr_policy_static_define", {}).get("policy_name")
            or caps_by_key.get("spring_te_color", {}).get("policy_name")
            or caps_by_key.get("spring_te_endpoint", {}).get("policy_name")
            or caps_by_key.get("spring_te_primary_segment_list", {}).get("policy_name")
            or derived_from_sl
        )
        if isinstance(sr_book, dict) and policy_name:
            sr_book[policy_name] = {
                "state": "ACTIVE",
                "color": caps_by_key.get("sr_policy_color_endpoint", {}).get("color")
                    or caps_by_key.get("spring_te_color", {}).get("color"),
                "endpoint": caps_by_key.get("sr_policy_color_endpoint", {}).get("endpoint")
                    or caps_by_key.get("spring_te_endpoint", {}).get("endpoint"),
                "binding_sid": (
                    caps_by_key.get("sr_policy_binding_sid", {}).get("binding_sid")
                    or caps_by_key.get("spring_te_binding_sid", {}).get("binding_sid")
                ),
            }
            changes.append({
                "kind": "sr_policy", "action": "applied",
                "policy_name": policy_name,
            })
    elif intent == "remove_sr_policy":
        sr_book = device.running_config.get("sr_policies")
        policy_name = (
            caps_by_key.get("no_sr_policy", {}).get("policy_name")
            or caps_by_key.get("no_sr_policy_static", {}).get("policy_name")
            or caps_by_key.get("delete_spring_te_path", {}).get("policy_name")
        )
        if isinstance(sr_book, dict) and policy_name and policy_name in sr_book:
            sr_book.pop(policy_name, None)
        changes.append({
            "kind": "sr_policy", "action": "removed",
            "policy_name": policy_name,
        })
    elif intent == "change_flex_algo_membership":
        flex_book = device.running_config.setdefault("flex_algo", {})
        algo_id = (
            caps_by_key.get("isis_flex_algo_definition", {}).get("flex_algo_id")
            or caps_by_key.get("flex_algo_definition", {}).get("flex_algo_id")
            or caps_by_key.get("isis_flex_algo_participate", {}).get("flex_algo_id")
        )
        if isinstance(flex_book, dict) and algo_id:
            flex_book[str(algo_id)] = {"state": "PARTICIPATING"}
            changes.append({
                "kind": "flex_algo", "action": "joined", "flex_algo_id": algo_id,
            })
    elif intent == "re_signal_sr_path":
        policy_name = (
            caps_by_key.get("sr_policy_reoptimize", {}).get("policy_name")
            or caps_by_key.get("sr_policy_resignal", {}).get("lsp_name")
            or caps_by_key.get("spring_te_resignal", {}).get("policy_name")
        )
        sr_book = device.running_config.get("sr_policies")
        if isinstance(sr_book, dict) and policy_name and policy_name in sr_book:
            sr_book[policy_name]["last_resignal"] = "applied"
        changes.append({
            "kind": "sr_policy", "action": "resignalled",
            "policy_name": policy_name,
        })
    return changes


def _parse_against_vendor(
    vendor: str, commands: list[str],
) -> tuple[list[tuple[str, dict[str, str]]], list[str]]:
    """Return (parsed: list[(grammar_key, captures)], unmatched lines)."""
    model = get_vendor_model(vendor)  # type: ignore[arg-type]
    parsed: list[tuple[str, dict[str, str]]] = []
    unmatched: list[str] = []
    for line in commands:
        match = model.match_command(line)
        if match is None:
            unmatched.append(line)
            continue
        parsed.append(match)
    return parsed, unmatched


def _matches_sequence(
    parsed: list[tuple[str, dict[str, str]]],
    expected: list[str],
) -> bool:
    if len(parsed) != len(expected):
        return False
    return [step for step, _ in parsed] == expected


def _apply_state(
    intent: str,
    device: Device,
    parsed: list[tuple[str, dict[str, str]]],
) -> list[dict[str, Any]]:
    """Apply the intent's effect to the runtime registry."""
    changes: list[dict[str, Any]] = []
    interface_name = next(
        (caps.get("interface") for _, caps in parsed if caps.get("interface")),
        None,
    )
    if intent == "interface_reset":
        if interface_name and interface_name in device.interfaces:
            iface = device.interfaces[interface_name]
            iface.oper_status = "UP"
            iface.admin_status = "UP"
            changes.append({
                "kind": "interface",
                "interface": interface_name,
                "oper_status": "UP",
                "admin_status": "UP",
            })
    elif intent == "interface_shutdown":
        if interface_name and interface_name in device.interfaces:
            iface = device.interfaces[interface_name]
            iface.admin_status = "DOWN"
            iface.oper_status = "DOWN"
            changes.append({
                "kind": "interface", "interface": interface_name,
                "admin_status": "DOWN", "oper_status": "DOWN",
            })
    elif intent == "interface_unshutdown":
        if interface_name and interface_name in device.interfaces:
            iface = device.interfaces[interface_name]
            iface.admin_status = "UP"
            iface.oper_status = "UP"
            changes.append({
                "kind": "interface", "interface": interface_name,
                "admin_status": "UP", "oper_status": "UP",
            })
    elif intent == "clear_bgp_neighbor":
        peer = next(
            (caps.get("neighbor") for _, caps in parsed if caps.get("neighbor")),
            None,
        )
        if peer:
            nbr = device.bgp_neighbors.get(peer)
            if nbr is not None:
                nbr.state = "Established"
                changes.append({
                    "kind": "bgp_neighbor", "peer": peer, "state": "Established",
                })
    elif intent == "enable_amf_overload_control":
        device.counters["n1_nas_reject_count"] = max(
            float(device.counters.get("n1_nas_reject_count", 0.0)), 50.0,
        )
        changes.append({"kind": "amf", "action": "overload_engaged"})
    elif intent == "clear_amf_overload_control":
        device.counters["n1_nas_reject_count"] = 0.0
        changes.append({"kind": "amf", "action": "overload_cleared"})
    return changes


def grade(
    *,
    device: str,
    vendor: str,
    intent: str,
    commands: list[str],
    apply_changes: bool = True,
) -> GraderResult:
    """Validate + optionally apply. `apply_changes=False` for dry-run."""
    dev = get_registry().get(device)
    if dev is None:
        return GraderResult(
            accepted=False, graded="INVALID",
            intent=intent, vendor=vendor, device=device,
            reason=f"unknown device: {device!r}",
        )
    if dev.vendor != vendor:
        return GraderResult(
            accepted=False, graded="INVALID",
            intent=intent, vendor=vendor, device=device,
            reason=(
                f"vendor mismatch: device is {dev.vendor!r}, "
                f"commands declared for {vendor!r}"
            ),
        )
    parsed, unmatched = _parse_against_vendor(vendor, commands)

    # SR intents land via the flexible anchor matcher — they tolerate
    # submode-helper lines that don't match any single grammar entry
    # (Iter 5 deep-gap A, 2026-06-01).
    sr_anchors = _INTENT_SR_ANCHORS.get((intent, vendor))
    if sr_anchors is not None:
        ok, anchor_matches = _matches_sr_anchors(parsed, sr_anchors)
        if not ok:
            return GraderResult(
                accepted=False, graded="INVALID",
                intent=intent, vendor=vendor, device=device,
                matched_steps=[step for step, _ in parsed],
                unmatched_commands=unmatched,
                reason=(
                    f"SR command sequence missing required anchor(s) "
                    f"for {intent!r} on {vendor!r}: expected "
                    f"{[a.grammar_key for a in sr_anchors]}, "
                    f"matched {anchor_matches}"
                ),
            )
        applied: list[dict[str, Any]] = []
        if apply_changes:
            applied = _apply_sr_state(intent, dev, parsed)
        return GraderResult(
            accepted=True, graded="VALID",
            intent=intent, vendor=vendor, device=device,
            matched_steps=anchor_matches,
            unmatched_commands=unmatched,
            applied_changes=applied,
        )

    # Legacy strict path for non-SR intents.
    if unmatched:
        return GraderResult(
            accepted=False, graded="INVALID",
            intent=intent, vendor=vendor, device=device,
            matched_steps=[step for step, _ in parsed],
            unmatched_commands=unmatched,
            reason=f"{len(unmatched)} command(s) failed vendor grammar",
        )
    expected = _INTENT_SEQUENCES.get((intent, vendor))
    if expected is None:
        return GraderResult(
            accepted=False, graded="INVALID",
            intent=intent, vendor=vendor, device=device,
            matched_steps=[step for step, _ in parsed],
            reason=(
                f"no grader sequence defined for intent {intent!r} on "
                f"vendor {vendor!r}"
            ),
        )
    if not _matches_sequence(parsed, expected):
        return GraderResult(
            accepted=False, graded="INVALID",
            intent=intent, vendor=vendor, device=device,
            matched_steps=[step for step, _ in parsed],
            reason=(
                f"command sequence does not match expected pattern "
                f"for {intent!r} on {vendor!r}: expected {expected}, "
                f"got {[step for step, _ in parsed]}"
            ),
        )
    applied = []
    if apply_changes:
        applied = _apply_state(intent, dev, parsed)
    return GraderResult(
        accepted=True, graded="VALID",
        intent=intent, vendor=vendor, device=device,
        matched_steps=expected, applied_changes=applied,
    )


__all__ = ["GraderResult", "grade"]
