"""MOVA MCP server (official MCP Python SDK 2.x, `MCPServer`, stdio transport).

Tools are the only way the agent can reach the domain engines. Each tool validates its
arguments and returns structured JSON: `{"ok": true, ...}` or
`{"ok": false, "error": {"code": ..., "message": ...}}`, with explicit units.
Resources (`mova://...`) feed the dashboard map/header and are not exposed to the LLM.
"""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from mova.domain.city import get_city, map_payload
from mova.domain.locations import resolve
from mova.domain.routing import RoutingError, calculate_options, compare_options
from mova.domain.simulation import simulation_context
from mova.domain.traffic import traffic_conditions

logging.basicConfig(level=logging.WARNING)

mcp = MCPServer(
    name="mova-mobility",
    title="MOVA Urban Mobility MCP Server",
    version="0.1.0",
    instructions=(
        "Tools for a fictional, simulated city. Resolve place names with resolve_location before "
        "planning routes; all times, fares and distances come from deterministic engines."
    ),
    log_level="WARNING",
)


def _guard(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except RoutingError as exc:
        return exc.as_result()
    except Exception as exc:  # unexpected failure -> structured error, never a crash
        logging.exception("tool failure")
        return {"ok": False, "error": {"code": "internal_error", "message": f"Tool failed: {exc}"}}


@mcp.tool(
    description=(
        "Get the current simulation context: day, time, scenario ID and seed, the user's home "
        "location ID, available transport modes and transit lines with fares. Use it for questions "
        "about the simulated day/time or when you need the home location ID."
    )
)
def get_simulation_context() -> dict[str, Any]:
    return _guard(simulation_context, get_city())


@mcp.tool(
    description=(
        "Resolve a place name in the simulated city (English or Turkish, e.g. 'home', 'university', "
        "'hastane') to a stable location_id. Returns status 'resolved' with location_id, "
        "'ambiguous' with candidates (ask the user to choose), or 'not_found' (the place does not "
        "exist; never invent it). Call it for every place the user names, even unfamiliar ones, "
        "before calculate_route_options."
    )
)
def resolve_location(
    query: Annotated[str, Field(description="Place name as written by the user, e.g. 'my home' or 'the university'.")],
) -> dict[str, Any]:
    return _guard(resolve, get_city(), query)


@mcp.tool(
    description=(
        "Get current road traffic in the simulated city: traffic level (light/moderate/heavy) and "
        "travel-time factor per road. Optionally filter by road name. Metro is not affected by road traffic."
    )
)
def get_traffic_conditions(
    road_name: Annotated[str | None, Field(description="Optional road name filter, e.g. 'ASD Avenue'.")] = None,
) -> dict[str, Any]:
    return _guard(traffic_conditions, get_city(), road_name)


@mcp.tool(
    description=(
        "Calculate route alternatives between two location IDs (from resolve_location) using walking, "
        "private car, bus and metro. Returns options with route_id, total time (min), arrival time, "
        "fare (simulated credits), walking distance (m), transfers, traffic exposure, reliability, legs "
        "and constraint checks, plus a summary naming the fastest and cheapest route_ids. Optional "
        "constraints (set them only when the user stated them): max_fare_credits, max_walking_m, "
        "max_transfers, arrive_by (HH:MM), avoid_modes."
    )
)
def calculate_route_options(
    origin_id: Annotated[str, Field(description="Origin location_id, e.g. 'loc_home'.")],
    destination_id: Annotated[str, Field(description="Destination location_id, e.g. 'loc_university'.")],
    max_fare_credits: Annotated[float | None, Field(description="Budget limit in simulated credits. Omit unless the user stated a budget.")] = None,
    max_walking_m: Annotated[float | None, Field(description="Maximum total walking distance in metres. Omit unless the user stated a limit.")] = None,
    max_transfers: Annotated[int | None, Field(description="Maximum number of transit transfers. Omit unless the user stated a limit.")] = None,
    arrive_by: Annotated[str | None, Field(description="Arrival deadline, 24-hour HH:MM. Omit unless the user stated a deadline.")] = None,
    avoid_modes: Annotated[list[str] | None, Field(description="Modes to exclude: 'car', 'bus', 'metro'. Omit unless the user asked to avoid a mode.")] = None,
) -> dict[str, Any]:
    result = _guard(
        calculate_options, get_city(), origin_id, destination_id,
        max_fare_credits=max_fare_credits, max_walking_m=max_walking_m, max_transfers=max_transfers,
        arrive_by=arrive_by, avoid_modes=avoid_modes,
    )
    if result.get("ok") is False and result["error"]["code"] == "unknown_location_id":
        # Help the model recover: suggest the ID if the text resolves unambiguously.
        for value in (origin_id, destination_id):
            if value not in get_city().locations:
                r = resolve(get_city(), value)
                if r.get("status") == "resolved":
                    result["error"].setdefault("did_you_mean", {})[value] = r["location"]["location_id"]
    return result


@mcp.tool(
    description=(
        "Compare two or more route options by route_id (as returned by calculate_route_options). "
        "Returns a side-by-side table, the best route per criterion (time, fare, walking, transfers, "
        "traffic exposure) and, for two routes, the differences."
    )
)
def compare_route_options(
    route_ids: Annotated[list[str], Field(description="Two or more route_id values from calculate_route_options.")],
) -> dict[str, Any]:
    return _guard(compare_options, get_city(), route_ids)


# ---- Resources for the dashboard (not tools; not offered to the LLM) ----------------------

@mcp.resource("mova://city/map", name="city_map", description="City geometry for the dashboard map.",
              mime_type="application/json")
def city_map_resource() -> str:
    return json.dumps(map_payload(get_city()))


@mcp.resource("mova://simulation/context", name="simulation_context",
              description="Current simulation context for the dashboard header.", mime_type="application/json")
def simulation_context_resource() -> str:
    return json.dumps(simulation_context(get_city()))


def main() -> None:
    get_city()  # fail fast on invalid data
    mcp.run()  # stdio transport


if __name__ == "__main__":
    main()
