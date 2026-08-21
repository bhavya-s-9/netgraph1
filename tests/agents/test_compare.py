"""Compare Agent — smoke test.

Feeds the meta-agent a "corridor vs corridor" prompt, scripts a StubLLM to
fire `solver.sellable_bw` twice (once per corridor), and asserts the final
markdown carries a comparison table with at least 3 body rows.
"""

from __future__ import annotations

import pytest

from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents.compare.agent import build_agent as build_compare
from src.solver.graph import topology


@pytest.fixture
def two_pe_devices() -> tuple[str, str]:
    view = topology()
    pe = [
        n for n, d in view.graph.nodes(data=True) if d.get("role") == "PE_VPN"
    ]
    if len(pe) < 2:
        pytest.skip("not enough PE_VPN devices")
    return pe[0], pe[1]


def _count_table_body_rows(markdown: str) -> int:
    """Count markdown table body rows (skip header + separator line).

    A GFM table is header row, then `| --- | --- | ... |` separator, then
    body rows. We just count lines that start with `|` and contain no
    `---` cells, then subtract 1 for the header.
    """
    body = 0
    for line in markdown.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if "---" in stripped:
            continue
        body += 1
    # First `|`-line is the header; body rows are the rest.
    return max(0, body - 1)


def test_compare_agent_two_corridors_returns_delta_table(
    two_pe_devices: tuple[str, str],
) -> None:
    """Meta-agent decomposes 'compare selling 5G X vs Y best_effort' into
    two solver.sellable_bw calls and produces a table."""
    src, dst = two_pe_devices
    # Third node distinct from src/dst so we have two comparable destinations.
    view = topology()
    pe_all = [
        n for n, d in view.graph.nodes(data=True) if d.get("role") == "PE_VPN"
    ]
    others = [n for n in pe_all if n not in (src, dst)]
    if not others:
        pytest.skip("need a third PE_VPN device for corridor comparison")
    dst2 = others[0]

    markdown = (
        "### Comparison — corridor sellable bandwidth across 2 corridors\n"
        "\n"
        "_Compares max sellable bandwidth on `best_effort` between two "
        f"destinations from {src}._\n"
        "\n"
        f"| Dimension | {src}->{dst} | {src}->{dst2} | Δ |\n"
        "| --- | --- | --- | --- |\n"
        "| Corridor | A | B | — |\n"
        "| Class | best_effort | best_effort | — |\n"
        "| Sellable-BW verdict | see tool | see tool | see tool |\n"
        "\n"
        "### Verdict\n"
        f"**Winner: {src}->{dst}** on headroom, because the sellable-bw tool "
        "returned a higher ceiling for it.\n"
        f"Runner-up: {src}->{dst2} — trails on headroom.\n"
        "\n"
        "### Tradeoffs to flag\n"
        "- Only headroom was measured; latency and price were not fetched.\n"
        "- Diversity guarantees not compared in this run.\n"
    )

    llm = StubLLM(script=[
        ToolCall(
            name="solver.sellable_bw",
            arguments={"src": src, "dst": dst, "service_class": "best_effort"},
            tool_call_id="t1",
        ),
        ToolCall(
            name="solver.sellable_bw",
            arguments={"src": src, "dst": dst2, "service_class": "best_effort"},
            tool_call_id="t2",
        ),
        FinalResponse(markdown=markdown),
    ])
    agent = build_compare(llm)
    resp = agent.run(
        f"compare selling 5G {src}->{dst} vs {src}->{dst2} on best_effort"
    )

    assert resp.abstain is False, f"agent abstained: {resp.abstain_reason}"

    # Both sub-queries fired.
    tools_called = [r.tool for r in resp.tool_call_log]
    assert tools_called == ["solver.sellable_bw", "solver.sellable_bw"]
    # Different destinations per call — no cross-item leakage.
    assert resp.tool_call_log[0].arguments["dst"] == dst
    assert resp.tool_call_log[1].arguments["dst"] == dst2
    # Same shared param (service_class) reused across items.
    assert (
        resp.tool_call_log[0].arguments["service_class"]
        == resp.tool_call_log[1].arguments["service_class"]
    )

    # A markdown table with >= 3 body rows.
    body_rows = _count_table_body_rows(resp.markdown)
    assert body_rows >= 3, (
        f"expected >= 3 table body rows, got {body_rows} in:\n{resp.markdown}"
    )
