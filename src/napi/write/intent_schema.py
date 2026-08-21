"""Intent JSON schema + validator — the contract between agents and NAPI-Write.

The Mitigation Agent and Post-Sales Agent emit structured intent JSON. NAPI-Write
NEVER accepts LLM-generated CLI; it only accepts an intent shape it can validate
and render itself. This file is the single source of truth for what a valid
intent looks like.

A v2 intent has a `intent_kind`, a target service / scope, and an ordered
`operations` list. Each operation has a verb (`reserve_capacity`,
`delta_reserve_capacity`, `migrate_service_path`, `release_capacity`,
`install_backup_path`, `remove_backup_path`, `set_interface_admin_state`,
`apply_qos_policy`) and a well-typed payload.

v3 swap: same shape, just persisted to Postgres and referenced by id in NSO
service models. The Python validator stays.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

OperationOp = Literal[
    "reserve_capacity",
    "delta_reserve_capacity",
    "release_capacity",
    "migrate_service_path",
    "install_backup_path",
    "remove_backup_path",
    "set_interface_admin_state",
    "apply_qos_policy",
]

# Intent kinds the executor recognises. Post-sales emits 5 kinds + rollback_*;
# mitigation v3 will emit `reroute`, `lsp_resignal`, etc.
KNOWN_INTENT_KINDS: frozenset[str] = frozenset({
    "bandwidth_upgrade", "bandwidth_downgrade",
    "path_swap", "add_diversity", "carrier_migration",
    "rollback_bandwidth_upgrade", "rollback_bandwidth_downgrade",
    "rollback_path_swap", "rollback_add_diversity",
    "rollback_carrier_migration",
    # mitigation-side intents (placeholder for future):
    "mitigation_reroute", "mitigation_lsp_resignal",
})


@dataclass(frozen=True, slots=True)
class ValidationError:
    field: str
    reason: str

    def __str__(self) -> str:
        return f"{self.field}: {self.reason}"


@dataclass(frozen=True, slots=True)
class ValidationResult:
    ok: bool
    errors: tuple[ValidationError, ...]

    @property
    def first_error(self) -> str | None:
        return str(self.errors[0]) if self.errors else None


def _err(field: str, reason: str) -> ValidationError:
    return ValidationError(field=field, reason=reason)


def _require_keys(d: dict[str, Any], keys: tuple[str, ...], prefix: str) -> list[ValidationError]:
    return [_err(f"{prefix}.{k}", "missing") for k in keys if k not in d]


def _validate_operation(op: Any, idx: int) -> list[ValidationError]:  # noqa: PLR0911, PLR0912
    prefix = f"operations[{idx}]"
    if not isinstance(op, dict):
        return [_err(prefix, "must be an object")]
    verb = op.get("op")
    if verb not in (
        "reserve_capacity", "delta_reserve_capacity", "release_capacity",
        "migrate_service_path", "install_backup_path", "remove_backup_path",
        "set_interface_admin_state", "apply_qos_policy",
    ):
        return [_err(f"{prefix}.op", f"unknown verb {verb!r}")]
    errors: list[ValidationError] = []
    if verb in ("reserve_capacity", "release_capacity"):
        errors += _require_keys(op, ("links", "service_class", "gbps"), prefix)
        if "gbps" in op and not isinstance(op["gbps"], (int, float)):
            errors.append(_err(f"{prefix}.gbps", "must be numeric"))
        if "links" in op and not isinstance(op["links"], list):
            errors.append(_err(f"{prefix}.links", "must be a list"))
    elif verb == "delta_reserve_capacity":
        errors += _require_keys(op, ("links", "service_class", "gbps_delta"), prefix)
        if "gbps_delta" in op and not isinstance(op["gbps_delta"], (int, float)):
            errors.append(_err(f"{prefix}.gbps_delta", "must be numeric"))
    elif verb == "migrate_service_path":
        errors += _require_keys(op, ("from", "to"), prefix)
        for side in ("from", "to"):
            if side in op and not isinstance(op[side], list):
                errors.append(_err(f"{prefix}.{side}", "must be a list of link_ids"))
    elif verb in ("install_backup_path", "remove_backup_path"):
        errors += _require_keys(op, ("primary_links", "backup_links"), prefix)
    elif verb == "set_interface_admin_state":
        errors += _require_keys(op, ("hostname", "interface", "state"), prefix)
        if op.get("state") not in ("up", "down"):
            errors.append(_err(f"{prefix}.state", "must be 'up' or 'down'"))
    elif verb == "apply_qos_policy":
        errors += _require_keys(op, ("hostname", "interface", "policy_name"), prefix)
    return errors


def validate_intent(intent: Any) -> ValidationResult:
    """Validate the top-level intent shape and every operation. Returns a
    ValidationResult — caller checks `.ok` and bails out on `.errors`."""
    if not isinstance(intent, dict):
        return ValidationResult(ok=False, errors=(_err("intent", "must be an object"),))
    errors: list[ValidationError] = []
    errors += _require_keys(
        intent,
        ("intent_id", "intent_kind", "service_id", "operations"),
        "intent",
    )
    kind = intent.get("intent_kind")
    if kind is not None and kind not in KNOWN_INTENT_KINDS:
        errors.append(_err("intent.intent_kind", f"unknown kind {kind!r}"))
    ops = intent.get("operations")
    if ops is not None:
        if not isinstance(ops, list):
            errors.append(_err("intent.operations", "must be a list"))
        else:
            if not ops:
                errors.append(_err("intent.operations", "must not be empty"))
            for i, op in enumerate(ops):
                errors += _validate_operation(op, i)
    return ValidationResult(ok=not errors, errors=tuple(errors))


def target_link_ids(intent: dict[str, Any]) -> tuple[str, ...]:
    """Links the push will actually modify (write or affect operationally).

    For maintenance + lock gates: a window covering a `from` link doesn't
    block a migrate (the whole point is to leave that link); a lock the
    operator holds doesn't need to cover the OLD path either. So we restrict
    targets to: reserve/release/delta links, migrate's `to`, install/remove
    backup's `backup_links`, top-level `new_path_link_ids` and
    `backup_path_link_ids`.
    """
    out: set[str] = set()
    for op in intent.get("operations", []) or []:
        if not isinstance(op, dict):
            continue
        verb = op.get("op")
        if verb in ("reserve_capacity", "release_capacity", "delta_reserve_capacity"):
            _add_links(out, op.get("links"))
        elif verb == "migrate_service_path":
            _add_links(out, op.get("to"))
        elif verb in ("install_backup_path", "remove_backup_path"):
            _add_links(out, op.get("backup_links"))
        # interface-level / qos ops don't carry link_ids; they're targeted
        # by hostname at render-time. No link-level addition here.
    _add_links(out, intent.get("new_path_link_ids"))
    _add_links(out, intent.get("backup_path_link_ids"))
    return tuple(sorted(out))


def context_link_ids(intent: dict[str, Any]) -> tuple[str, ...]:
    """Links the push REFERENCES but does not modify — the old path being
    moved away from, the primary path under which a backup is being
    installed. Useful for blast-radius / 'what services live on the
    reference path' inspection, NOT for maintenance / lock gates.
    """
    out: set[str] = set()
    for op in intent.get("operations", []) or []:
        if not isinstance(op, dict):
            continue
        verb = op.get("op")
        if verb == "migrate_service_path":
            _add_links(out, op.get("from"))
        elif verb in ("install_backup_path", "remove_backup_path"):
            _add_links(out, op.get("primary_links"))
    _add_links(out, intent.get("current_path_link_ids"))
    return tuple(sorted(out - set(target_link_ids(intent))))


def affected_link_ids(intent: dict[str, Any]) -> tuple[str, ...]:
    """Union of `target_link_ids` and `context_link_ids`. Older callers used
    this for everything — kept for compatibility, but gates that need to
    distinguish "I'm about to modify this" from "I'm referencing this" must
    use the two specific helpers."""
    return tuple(sorted(set(target_link_ids(intent)) | set(context_link_ids(intent))))


def _add_links(out: set[str], v: Any) -> None:
    if not isinstance(v, list):
        return
    for lid in v:
        if isinstance(lid, str):
            out.add(lid)
