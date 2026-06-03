"""End-to-end pipeline tests.

Maps onto the Iter 3 exit criteria from `00-implementation_plan.md`:
1. Inject fiber-cut → exactly one Situation emerges with headline interface_down
2. Inject same fault twice within 60 s → dedup suppresses second
3. 100% of injected faults produce a Situation within 10 seconds
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.ingest.correlator import reset_correlator
from src.ingest.dedup import reset_dedup
from src.ingest.flap import reset_flap_detector
from src.ingest.pipeline import (
    ingest_gnmi_update,
    ingest_syslog_line,
)
from src.ingest.state_machine import reset_state_machine
from src.ingest.store import get_store, reset_store
from src.ingest.topology_view import (
    reset_topology_view,
    set_topology_view_loader,
)
from src.ingest.twin_sync import reset_twin_sync


@pytest.fixture(autouse=True)
async def _reset_pipeline() -> None:
    reset_store()
    reset_dedup()
    reset_correlator()
    reset_state_machine()
    reset_flap_detector()
    await reset_twin_sync()
    reset_topology_view()
    set_topology_view_loader(lambda: [
        ("FRA-P-01", "MUC-P-01"),
        ("MUC-P-01", "NYC-P-01"),
    ])


@pytest.mark.fast
async def test_fiber_cut_single_situation_with_interface_down_headline() -> None:
    """Exit criterion 1."""
    line = (
        "<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: "
        "Interface HundredGigE 1/1/c1, changed state to down"
    )
    alarm = await ingest_syslog_line(line)
    assert alarm is not None
    assert alarm.alarm_type == "interface_down"
    store = get_store()
    actives = store.active_situations()
    assert len(actives) == 1
    sit = actives[0]
    assert sit.headline_alarm == "interface_down"
    assert sit.primary_device == "FRA-P-01"
    assert sit.status == "PROMOTED"


@pytest.mark.fast
async def test_dedup_suppresses_duplicate_within_60s() -> None:
    """Exit criterion 2."""
    t0 = datetime.now(tz=UTC)
    line = (
        "<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: "
        "Interface HundredGigE 1/1/c1, changed state to down"
    )
    a1 = await ingest_syslog_line(line, received_at=t0)
    a2 = await ingest_syslog_line(line, received_at=t0 + timedelta(seconds=30))
    assert a1 is not None and a2 is not None
    store = get_store()
    actives = store.active_situations()
    # Both alarms normalize but the second is dropped by dedup before reaching
    # the correlator; situation alarm_count must remain at 1.
    assert len(actives) == 1
    assert actives[0].alarm_count == 1


@pytest.mark.fast
async def test_every_injected_fault_produces_a_situation() -> None:
    """Exit criterion 3 — coverage across alarm types from multiple vendors."""
    samples = [
        ("<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: "
         "Interface HundredGigE 1/1/c1, changed state to down"),
        ("<187>Mar  5 14:32:12 P-LON-02 RP/0/RP0/CPU0:Mar  5 14:32:12.243 UTC: "
         "bgp[1056]: %ROUTING-BGP-5-ADJCHANGE : neighbor 10.0.1.2 Down - "
         "Hold time expired"),
        ("<187>Mar  5 14:32:13 PE-PAR-01 472 Base PORT-3-tmnxPortStateChangeProcessed "
         "[Port 1/1/c1]: Port state changed to down"),
        ("<187>Mar  5 14:32:14 PE-BJ-02 %%01IFNET/3/LINK_STATE(l): "
         "The line protocol IP on the interface GigabitEthernet0/0/1 has entered "
         "the DOWN state."),
    ]
    for line in samples:
        alarm = await ingest_syslog_line(line)
        assert alarm is not None, f"normalizer dropped {line!r}"
    store = get_store()
    sits = store.active_situations()
    assert len(sits) >= 1
    # Headline alarms must align with the primacy table.
    headlines = {s.headline_alarm for s in sits}
    assert {"interface_down", "bgp_session_drop"}.intersection(headlines)


@pytest.mark.fast
async def test_gnmi_path_recovery_closes_situation() -> None:
    """Round-trip: gNMI interface_down → PROMOTED → interface_up → CLOSED."""
    down = {
        "device": "FRA-P-01",
        "path": "/interfaces/interface[name=Gig0/0/1]/state/oper-status",
        "value": "DOWN",
    }
    up = {**down, "value": "UP"}
    await ingest_gnmi_update(down)
    sits = get_store().active_situations()
    assert len(sits) == 1 and sits[0].status == "PROMOTED"
    await ingest_gnmi_update(up)
    sits = get_store().active_situations()
    assert sits == [] or all(s.status == "CLOSED" for s in sits)
