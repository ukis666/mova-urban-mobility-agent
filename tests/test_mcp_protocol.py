"""Real MCP protocol tests: spawn the MOVA server over stdio and use the real MCP client.

No LLM is involved. These prove discovery, tool invocation, structured results and errors
travel through the MCP protocol.
"""

import pytest

from mova.mcp_client import McpToolClient

EXPECTED_TOOLS = {
    "get_simulation_context", "resolve_location", "get_traffic_conditions",
    "calculate_route_options", "compare_route_options", "check_route",
}


def with_mcp(fn):
    """Run the test body inside one MCP client session (opened and closed in the same task)."""
    async def wrapper():
        async with McpToolClient() as client:
            await fn(client)
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


@with_mcp
async def test_initialize_and_discover_tools(mcp):
    assert mcp.server_name == "mova-mobility"
    specs = await mcp.list_tools()
    names = {s.name for s in specs}
    assert EXPECTED_TOOLS <= names
    for s in specs:
        assert s.description, f"{s.name} has no description"
        assert s.input_schema.get("type") == "object"
    calc = next(s for s in specs if s.name == "calculate_route_options")
    assert set(calc.input_schema["required"]) == {"origin_id", "destination_id"}


@with_mcp
async def test_multi_tool_route_flow_over_mcp(mcp):
    home = await mcp.call_tool("resolve_location", {"query": "my home"})
    uni = await mcp.call_tool("resolve_location", {"query": "university"})
    assert home.ok and uni.ok
    routes = await mcp.call_tool("calculate_route_options", {
        "origin_id": home.data["location"]["location_id"],
        "destination_id": uni.data["location"]["location_id"],
        "max_fare_credits": 5,
    })
    assert routes.ok and len(routes.data["options"]) >= 3
    s = routes.data["summary"]
    cmp = await mcp.call_tool("compare_route_options", {"route_ids": [s["fastest_route_id"], s["cheapest_route_id"]]})
    assert cmp.ok and cmp.data["best_by"]["time"] == s["fastest_route_id"]


@with_mcp
async def test_context_and_traffic_tools(mcp):
    ctx = await mcp.call_tool("get_simulation_context", {})
    assert ctx.ok and ctx.data["day"] == "Monday" and ctx.data["home_location_id"] == "loc_home"
    traffic = await mcp.call_tool("get_traffic_conditions", {"road_name": "ASD Avenue"})
    assert traffic.ok and traffic.data["roads"][0]["traffic_level"] == "heavy"


@with_mcp
async def test_structured_errors_over_mcp(mcp):
    bad_budget = await mcp.call_tool("calculate_route_options",
                                     {"origin_id": "loc_home", "destination_id": "loc_hospital", "max_fare_credits": -5})
    assert not bad_budget.ok and bad_budget.data["error"]["code"] == "invalid_constraint"
    bad_id = await mcp.call_tool("calculate_route_options", {"origin_id": "home", "destination_id": "loc_university"})
    assert not bad_id.ok and bad_id.data["error"]["did_you_mean"]["home"] == "loc_home"
    wrong_type = await mcp.call_tool("calculate_route_options",
                                     {"origin_id": "loc_home", "destination_id": "loc_university", "max_fare_credits": "lots"})
    assert not wrong_type.ok and wrong_type.data["error"]["code"] == "tool_error"
    missing = await mcp.call_tool("no_such_tool", {})
    assert not missing.ok


@with_mcp
async def test_dashboard_resources(mcp):
    m = await mcp.read_resource_json("mova://city/map")
    assert 100 <= len(m["nodes"]) <= 150 and m["roads"] and m["transit_lines"]
    assert m["map"]["river"]["points"] and m["map"]["areas"] and m["map"]["districts"]
    assert all(len(ln["path"]) >= len(ln["stops"]) for ln in m["transit_lines"])
    ctx = await mcp.read_resource_json("mova://simulation/context")
    assert ctx["time"] == "08:15"


@with_mcp
async def test_disruption_invalidates_route_over_mcp(mcp):
    """Phase 5: a route found earlier is re-checked after a disruption and reported as blocked."""
    routes = await mcp.call_tool("calculate_route_options", {"origin_id": "loc_home", "destination_id": "loc_university"})
    assert routes.ok
    rid = "rt:loc_home:loc_university:bus_metro"
    ok = await mcp.call_tool("check_route", {"route_id": rid})
    assert ok.ok and ok.data["status"] == "ok"
    dis = await mcp.call_tool("control_simulation", {"action": "add_disruption", "kind": "line_suspension", "target": "M1"})
    assert dis.ok and dis.data["disruptions"][0]["target"] == "M1"
    try:
        chk = await mcp.call_tool("check_route", {"route_id": rid})
        assert chk.ok and chk.data["status"] == "blocked" and chk.data["previous"]["revision"] != dis.data["revision"]
        bad = await mcp.call_tool("check_route", {"route_id": "rt:nowhere"})
        assert not bad.ok and bad.data["error"]["code"] == "unknown_route_id"
    finally:
        await mcp.call_tool("control_simulation", {"action": "clear_disruptions"})
