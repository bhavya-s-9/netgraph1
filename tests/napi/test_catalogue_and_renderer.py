"""Catalogue loader + Jinja2 renderer tests."""

from __future__ import annotations

import pytest

from src.napi.catalogue import (
    get_intent,
    intent_supports_vendor,
    list_intent_ids,
    load_catalogue,
)
from src.napi.renderer import RenderError, render


@pytest.mark.fast
def test_catalogue_loads_intents() -> None:
    """20 original + 4 SR/FlexAlgo intents (Decision 2, 2026-06-01)."""
    catalogue = load_catalogue()
    assert len(catalogue.intents) == 24
    # Reversal map present per `05-intent_catalogue.md`.
    assert len(catalogue.reversal_map) >= 10
    assert "interface_shutdown" in catalogue.reversal_map
    # SR intent IDs registered after 2026-06-01 retrofit.
    ids = {intent.id for intent in catalogue.intents}
    assert {
        "apply_sr_policy",
        "remove_sr_policy",
        "change_flex_algo_membership",
        "re_signal_sr_path",
    }.issubset(ids)


@pytest.mark.fast
def test_intent_ids_are_unique_and_well_formed() -> None:
    ids = list_intent_ids()
    assert len(ids) == len(set(ids))
    assert all(i.islower() and i.replace("_", "").isalnum() for i in ids)


@pytest.mark.fast
def test_intent_vendor_filter() -> None:
    assert intent_supports_vendor("interface_reset", "cisco_iosxe") is True
    assert intent_supports_vendor("enable_amf_overload_control", "ericsson") is True
    assert intent_supports_vendor("interface_reset", "ericsson") is False


@pytest.mark.fast
def test_render_interface_reset_cisco_iosxe() -> None:
    """Iter 5 exit criterion (1/2): Cisco IOS-XE pair."""
    commands = render(
        "interface_reset",
        vendor="cisco_iosxe",
        params={"device": "PE-FRA-03", "interface": "GigabitEthernet0/0/1"},
    )
    assert commands == [
        "configure terminal",
        "interface GigabitEthernet0/0/1",
        "shutdown",
        "no shutdown",
        "end",
    ]


@pytest.mark.fast
def test_render_interface_reset_nokia_sros() -> None:
    """Iter 5 exit criterion (2/2): Nokia SR-OS pair.

    Per `docs_netgraph/00-implementation_plan.md` Iter 5 exit criteria:
    "Same intent on Cisco device produces correct IOS-XE commands" +
    "Intent `interface_reset` on Nokia device produces correct SR-OS
    commands". Nokia MD-CLI uses `admin-state disable/enable` instead of
    the IOS-XE shut/no-shut pair, and requires an explicit `commit` after
    each config change.
    """
    commands = render(
        "interface_reset",
        vendor="nokia_sros",
        params={"device": "PE-PAR-01", "interface": "1/1/c1"},
    )
    assert commands == [
        "edit-config exclusive",
        '/configure router interface "1/1/c1" admin-state disable',
        "commit",
        '/configure router interface "1/1/c1" admin-state enable',
        "commit",
        "quit",
    ]


@pytest.mark.fast
def test_render_clear_bgp_neighbor_variant() -> None:
    commands = render(
        "clear_bgp_neighbor",
        vendor="cisco_iosxe",
        params={
            "device": "PE-FRA-03",
            "neighbor_ip": "10.0.1.5",
            "address_family": "ipv4_unicast",
            "soft": True,
        },
    )
    assert commands == ["clear ip bgp 10.0.1.5 soft"]


@pytest.mark.fast
def test_render_apply_bgp_dampening_converts_units() -> None:
    """Per `05-intent_catalogue.md` § conversions: half_life_sec → min."""
    commands = render(
        "apply_bgp_dampening",
        vendor="cisco_iosxe",
        params={
            "device": "PE",
            "neighbor_ip": "10.0.1.5",
            "local_as": 65000,
            "half_life_sec": 900,
            "reuse_threshold": 750,
            "suppress_threshold": 2000,
            "max_suppress_sec": 3600,
        },
    )
    assert "bgp dampening 15 750 2000 60" in " ".join(commands)


@pytest.mark.fast
def test_render_rejects_unsupported_vendor() -> None:
    with pytest.raises(RenderError):
        render(
            "enable_amf_overload_control",
            vendor="cisco_iosxe",
            params={"device": "PE", "target_load_reduction_pct": 50},
        )


@pytest.mark.fast
def test_intent_has_safety_class_and_sla() -> None:
    for intent_id in ("interface_reset", "traffic_failover", "rollback_to_golden"):
        intent = get_intent(intent_id)
        assert intent.safety_class in (
            "low_risk", "medium_risk", "high_risk", "non_reversible",
        )
        assert intent.default_sla_sec > 0
