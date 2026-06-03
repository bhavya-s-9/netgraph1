"""Iter 6.2 tool-wrapper tests.

Focus: D5 scope enforcement + D6 typo fuzzy match + routing_mode
threading. HTTP calls are stubbed via `respx`-style monkey-patching of
the underlying httpx client so the tests don't need the live twin.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from src.agents.tools import (
    ALL_TOOLS,
    NAPI_TOOLS,
    TWIN_TOOLS,
    napi_render,
    twin_alternate_paths,
    twin_get_device,
    twin_neighbours,
    twin_shortest_path,
)


# ---- helpers ---------------------------------------------------------


def _resp(status: int, body: Any, *, method: str = "GET") -> httpx.Response:
    """Build an httpx.Response with a request attached so `raise_for_status`
    can run without an AttributeError."""
    return httpx.Response(
        status_code=status,
        json=body,
        request=httpx.Request(method, "http://test.local"),
    )


def _mock_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    target_getter: str,
    responses: dict[tuple[str, str], httpx.Response],
) -> list[tuple[str, str, dict[str, Any] | None]]:
    """Replace the shared httpx client with a recorder + mock.

    The tool modules import the client getter by name at module-load
    time, so we must patch each importing module's local binding —
    `_clients` patches alone don't reach them.
    """
    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    class _MockClient:
        is_closed = False

        async def get(self, url: str, params: dict[str, Any] | None = None, **_: Any) -> httpx.Response:
            calls.append(("GET", url, params))
            return responses.get(("GET", url)) or _resp(200, {})

        async def post(self, url: str, json: dict[str, Any] | None = None, **_: Any) -> httpx.Response:
            calls.append(("POST", url, json))
            return responses.get(("POST", url)) or _resp(200, {}, method="POST")

        async def aclose(self) -> None:
            self.is_closed = True

    fake = _MockClient()
    # Patch every tool module that imported this getter at load time.
    if target_getter == "get_twin_client":
        import src.agents.tools.twin_tools as _tt
        monkeypatch.setattr(_tt, "get_twin_client", lambda: fake)
    elif target_getter == "get_napi_client":
        import src.agents.tools.napi_tools as _nt
        monkeypatch.setattr(_nt, "get_napi_client", lambda: fake)
    elif target_getter == "get_ingest_client":
        import src.agents.tools._clients as _cl
        monkeypatch.setattr(_cl, "get_ingest_client", lambda: fake)
    return calls


# ---- D5 scope enforcement -------------------------------------------


@pytest.mark.fast
async def test_twin_get_device_refuses_out_of_scope() -> None:
    """Caller passes scope_devices but asks for a device outside it.

    Returns `out_of_scope` reason but still surfaces fuzzy suggestions
    within scope (D5 + D6 interplay; the scope lock is preserved while
    the operator gets a 'did you mean…?' hint).
    """
    result = await twin_get_device(
        "edge-fra",
        scope_devices=["edge-par", "edge-lon"],
    )
    assert result["found"] is False
    assert result["reason"] == "out_of_scope"
    assert result["requested"] == "edge-fra"
    assert result["scope_devices"] == ["edge-par", "edge-lon"]
    # "edge-fra" → no in-scope hostname within Levenshtein 2 of it
    # (edge-par and edge-lon both differ by 2 chars in the 3-char suffix).
    assert isinstance(result["suggestions"], list)


@pytest.mark.fast
async def test_twin_get_device_in_scope_hits_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        ("GET", "/topology/device/edge-par"): _resp(200, {"hostname": "edge-par", "role": "PE"}),
    }
    calls = _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    result = await twin_get_device("edge-par", scope_devices=["edge-par"])
    assert result["found"] is True
    assert result["device"]["hostname"] == "edge-par"
    assert calls[0] == ("GET", "/topology/device/edge-par", None)


@pytest.mark.fast
async def test_twin_shortest_path_endpoint_out_of_scope() -> None:
    result = await twin_shortest_path(
        "edge-par", "edge-fra", scope_devices=["edge-par", "edge-lon"],
    )
    assert result["found"] is False
    assert result["reason"] == "endpoint_out_of_scope"
    assert result["endpoint"] == "edge-fra"


@pytest.mark.fast
async def test_twin_neighbours_filters_output_to_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        ("GET", "/topology/neighbors/edge-par"): _resp(200, {
            "items": [
                {"hostname": "edge-lon", "hops": 1},
                {"hostname": "edge-fra", "hops": 1},
                {"hostname": "core-par", "hops": 1},
            ],
            "count": 3,
        }),
    }
    _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    result = await twin_neighbours(
        "edge-par", scope_devices=["edge-par", "edge-lon"],
    )
    # Only edge-lon survives the scope filter.
    assert result["count"] == 1
    assert result["items"] == [{"hostname": "edge-lon", "hops": 1}]


# ---- D6 typo fuzzy match --------------------------------------------


@pytest.mark.fast
async def test_twin_get_device_typo_out_of_scope_gets_fuzzy_suggestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Typo 'edge-pat' isn't in scope but is Levenshtein 1 from 'edge-par'.
    The scope lock is preserved (reason=out_of_scope) AND the operator
    gets the 'did you mean…?' hint (D5 + D6 interplay)."""
    _mock_client(monkeypatch, target_getter="get_twin_client", responses={})
    result = await twin_get_device(
        "edge-pat",
        scope_devices=["edge-par", "edge-lon", "edge-fra"],
    )
    assert result["found"] is False
    assert result["reason"] == "out_of_scope"
    assert "edge-par" in result["suggestions"]


@pytest.mark.fast
async def test_twin_get_device_in_scope_404_returns_unknown_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hostname IS in scope but the twin has no such device → 404 →
    unknown_hostname reason (the rare race where scope is stale)."""
    responses = {
        ("GET", "/topology/device/edge-par"): _resp(404, {"error": "unknown"}),
    }
    _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    result = await twin_get_device(
        "edge-par",
        scope_devices=["edge-par", "edge-lon"],
    )
    assert result["found"] is False
    assert result["reason"] == "unknown_hostname"


@pytest.mark.fast
async def test_twin_get_device_404_far_typo_no_suggestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """'completely-different' is far from anything in scope → no suggestions."""
    responses = {
        ("GET", "/topology/device/completely-different"): _resp(404, {"error": "unknown"}),
    }
    _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    # 'completely-different' must also pass the scope check first;
    # add it to scope so we reach the 404 path.
    result = await twin_get_device(
        "completely-different",
        scope_devices=["completely-different", "edge-par", "edge-lon"],
    )
    assert result["found"] is False
    assert result["suggestions"] == []


# ---- routing_mode threading ----------------------------------------


@pytest.mark.fast
async def test_twin_alternate_paths_forwards_routing_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        ("GET", "/topology/paths"): _resp(200, {"paths": [["edge-par", "core-par", "edge-fra"]]}),
    }
    calls = _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    await twin_alternate_paths(
        "edge-par", "edge-fra", k=3,
        routing_mode="sr_policy",
        scope_devices=["edge-par", "edge-fra"],
    )
    method, url, params = calls[0]
    assert method == "GET"
    assert url == "/topology/paths"
    assert params is not None
    assert params["routing_mode"] == "sr_policy"
    assert params["k"] == 3
    # flex_algo_id only when routing_mode == "flex_algo"
    assert "flex_algo_id" not in params


@pytest.mark.fast
async def test_twin_alternate_paths_forwards_flex_algo_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {("GET", "/topology/paths"): _resp(200, {})}
    calls = _mock_client(monkeypatch, target_getter="get_twin_client", responses=responses)
    await twin_alternate_paths(
        "edge-par", "edge-fra",
        routing_mode="flex_algo", flex_algo_id=129,
        scope_devices=["edge-par", "edge-fra"],
    )
    _m, _u, params = calls[0]
    assert params is not None
    assert params["routing_mode"] == "flex_algo"
    assert params["flex_algo_id"] == 129


# ---- napi tools scope ----------------------------------------------


@pytest.mark.fast
async def test_napi_render_refuses_out_of_scope_device() -> None:
    result = await napi_render(
        "interface_reset",
        {"device": "edge-fra", "interface": "GigE0/0/0"},
        scope_devices=["edge-par"],
    )
    assert result["ok"] is False
    assert result["reason"] == "device_out_of_scope"


@pytest.mark.fast
async def test_napi_render_in_scope_hits_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        ("POST", "/napi/render"): _resp(200, {"commands": ["shut", "no shut"]}, method="POST"),
    }
    _mock_client(monkeypatch, target_getter="get_napi_client", responses=responses)
    result = await napi_render(
        "interface_reset",
        {"device": "edge-par", "interface": "GigE0/0/0"},
        scope_devices=["edge-par"],
    )
    assert result["ok"] is True
    assert result["result"]["commands"] == ["shut", "no shut"]


# ---- registry hygiene -----------------------------------------------


@pytest.mark.fast
def test_all_tools_have_unique_names() -> None:
    names = list(ALL_TOOLS)
    assert len(names) == len(set(names))


@pytest.mark.fast
def test_twin_tools_declare_required_path_params() -> None:
    """Path-query tools must declare src + dst as required."""
    for key in ("twin.shortest_path", "twin.alternate_paths"):
        decl = TWIN_TOOLS[key].declaration
        assert set(decl["function"]["parameters"]["required"]) == {"src", "dst"}


@pytest.mark.fast
def test_napi_tools_have_intent_id_param() -> None:
    for key in ("napi.render", "napi.dry_run", "napi.create_plan"):
        decl = NAPI_TOOLS[key].declaration
        assert "intent_id" in decl["function"]["parameters"]["properties"]
