"""Intent JSON schema + validator."""

from __future__ import annotations

from src.napi.write.intent_schema import (
    KNOWN_INTENT_KINDS,
    affected_link_ids,
    validate_intent,
)


def _good_intent() -> dict:
    return {
        "intent_id": "intent-001",
        "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-000000",
        "operations": [
            {"op": "delta_reserve_capacity",
             "links": ["L-1", "L-2"],
             "service_class": "real_time",
             "gbps_delta": 10},
        ],
    }


def test_validate_passes_on_good_intent() -> None:
    r = validate_intent(_good_intent())
    assert r.ok
    assert r.errors == ()


def test_validate_rejects_unknown_kind() -> None:
    bad = _good_intent()
    bad["intent_kind"] = "do_evil"
    r = validate_intent(bad)
    assert not r.ok
    assert any("intent_kind" in str(e) for e in r.errors)


def test_validate_rejects_missing_top_level_keys() -> None:
    r = validate_intent({"intent_kind": "bandwidth_upgrade"})
    assert not r.ok
    fields = {e.field for e in r.errors}
    assert "intent.intent_id" in fields
    assert "intent.service_id" in fields
    assert "intent.operations" in fields


def test_validate_rejects_empty_operations() -> None:
    bad = _good_intent()
    bad["operations"] = []
    r = validate_intent(bad)
    assert not r.ok
    assert any("must not be empty" in e.reason for e in r.errors)


def test_validate_rejects_unknown_op_verb() -> None:
    bad = _good_intent()
    bad["operations"] = [{"op": "rm_-rf", "links": []}]
    r = validate_intent(bad)
    assert not r.ok
    assert any("unknown verb" in e.reason for e in r.errors)


def test_validate_rejects_non_numeric_gbps() -> None:
    bad = _good_intent()
    bad["operations"] = [{"op": "reserve_capacity", "links": ["L-1"],
                          "service_class": "real_time", "gbps": "ten"}]
    r = validate_intent(bad)
    assert not r.ok
    assert any("must be numeric" in e.reason for e in r.errors)


def test_validate_set_interface_admin_state_constrains_value() -> None:
    intent = _good_intent()
    intent["operations"] = [{"op": "set_interface_admin_state",
                             "hostname": "h", "interface": "Eth0", "state": "neither"}]
    r = validate_intent(intent)
    assert not r.ok
    assert any("up' or 'down'" in e.reason for e in r.errors)


def test_affected_link_ids_collects_all_link_keys() -> None:
    intent = {
        "operations": [
            {"op": "reserve_capacity", "links": ["L-A", "L-B"]},
            {"op": "migrate_service_path", "from": ["L-B"], "to": ["L-C"]},
            {"op": "install_backup_path",
             "primary_links": ["L-D"], "backup_links": ["L-E", "L-F"]},
        ],
        "new_path_link_ids": ["L-G"],
    }
    lids = affected_link_ids(intent)
    assert set(lids) == {"L-A", "L-B", "L-C", "L-D", "L-E", "L-F", "L-G"}


def test_all_post_sales_kinds_are_known() -> None:
    """Every kind post-sales' build_intent emits must be accepted here."""
    for k in (
        "bandwidth_upgrade", "bandwidth_downgrade",
        "path_swap", "add_diversity", "carrier_migration",
        "rollback_bandwidth_upgrade",
    ):
        assert k in KNOWN_INTENT_KINDS, f"missing {k!r} from KNOWN_INTENT_KINDS"
