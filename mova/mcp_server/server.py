"""MOVA MCP server (official MCP Python SDK 2.x, `MCPServer`, stdio transport).

Tools are the only way the agent can reach the domain engines. Each tool validates its
arguments and returns structured JSON: `{"ok": true, ...}` or
`{"ok": false, "error": {"code": ..., "message": ...}}`, with explicit units.
Resources (`mova://...`) feed the dashboard map/header and are not exposed to the LLM.
"""

from __future__ import annotations

import json
import logging
from collections import OrderedDict
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from mova.config import PROJECT_ROOT
from mova.domain.city import get_city, map_payload
from mova.domain.locations import resolve
from mova.domain.routing import RoutingError, calculate_options, check_route as check_route_engine, compare_options
from mova.domain.simulation import simulation_context
from mova.domain.traffic import level_for, road_factors, traffic_conditions
from mova.domain.world import World, WorldError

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

# The single authority for simulation time and scenario (D-017). Created lazily so importing the
# module (e.g. in tests) does not start a scenario.
_WORLD: World | None = None
# Recently computed route options: route_id -> (option, scenario). compare_route_options uses
# these exact values so a comparison never silently mixes traffic states.
_ROUTE_CACHE: "OrderedDict[str, tuple[dict, dict]]" = OrderedDict()
_ROUTE_ARGS: dict[str, dict] = {}   # route_id -> constraints it was calculated with (for check_route)
DASHBOARD_ONLY = {"audience": "dashboard"}  # tools with this meta are not offered to the LLM


def world() -> World:
    global _WORLD
    if _WORLD is None:
        _WORLD = World.from_city(get_city().raw, state_file=PROJECT_ROOT / "runtime" / "simulation_state.json")
    return _WORLD


def _guard(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except (RoutingError, WorldError) as exc:
        return exc.as_result()
    except Exception as exc:  # unexpected failure -> structured error, never a crash
        logging.exception("tool failure")
        return {"ok": False, "error": {"code": "internal_error", "message": f"Tool failed: {exc}"}}


@mcp.tool(
    description=(
        "Get the current simulation context: day, time, period (e.g. weekday morning peak), scenario "
        "ID, seed and revision, the user's home location ID, available transport modes and transit "
        "lines with fares. Use it for questions about the simulated day/time."
    )
)
def get_simulation_context() -> dict[str, Any]:
    return _guard(lambda: simulation_context(get_city(), world().status()))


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
        "Get road traffic in the simulated city at the current simulation time: traffic level "
        "(light/moderate/heavy), travel-time factor, change versus the road's baseline and the active "
        "time profile per road. Without a road name it lists the busiest roads. Metro is not affected "
        "by road traffic."
    )
)
def get_traffic_conditions(
    road_name: Annotated[str | None, Field(description="Optional road name filter, e.g. 'ASD Avenue'.")] = None,
) -> dict[str, Any]:
    return _guard(lambda: traffic_conditions(get_city(), world().snapshot(), road_name))


@mcp.tool(
    description=(
        "Calculate route alternatives between two location IDs (from resolve_location) using walking, "
        "private car, bus and metro. Returns options with route_id, total time (min), arrival time, "
        "total cost (fare_credits, simulated credits; car = fuel + congestion fuel + operating cost + "
        "parking) with cost_breakdown, walking distance (m), transfers, traffic exposure, delay risk, "
        "reliability, legs and constraint checks, plus a summary naming the fastest, cheapest, "
        "cheapest motorised, most reliable, fewest-transfer and least-walking route_ids. Optional "
        "constraints (set them only when the user stated them): max_fare_credits, max_walking_m, "
        "max_transfers, arrive_by (HH:MM), avoid_modes; optional preference (a soft wish, not a limit). Traffic is evaluated at the current "
        "simulation time unless departure_time/departure_day ask about another time. Results carry "
        "the scenario revision they were computed on."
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
    departure_time: Annotated[str | None, Field(description="Departure time HH:MM for a what-if question about another time. Omit to depart now (current simulation time).")] = None,
    departure_day: Annotated[str | None, Field(description="Departure day (Monday..Sunday) for a what-if question. Omit for today.")] = None,
    preference: Annotated[Literal["fastest", "cheapest", "cheapest_motorised", "most_reliable", "fewest_transfers", "least_walking", "least_traffic"] | None, Field(description="The user's stated preference among feasible options. Omit unless the user expressed one.")] = None,
) -> dict[str, Any]:
    snap = world().snapshot()  # one consistent world state for the whole calculation
    result = _guard(
        calculate_options, get_city(), origin_id, destination_id,
        max_fare_credits=max_fare_credits, max_walking_m=max_walking_m, max_transfers=max_transfers,
        arrive_by=arrive_by, avoid_modes=avoid_modes, world=snap,
        departure_time=departure_time, departure_day=departure_day, preference=preference,
    )
    if result.get("ok"):
        constraints = {k: v for k, v in {"max_fare_credits": max_fare_credits, "max_walking_m": max_walking_m,
                                          "max_transfers": max_transfers, "arrive_by": arrive_by,
                                          "avoid_modes": avoid_modes}.items() if v is not None}
        for opt in result["options"]:
            _ROUTE_CACHE[opt["route_id"]] = (opt, result["scenario"])
            _ROUTE_CACHE.move_to_end(opt["route_id"])
            _ROUTE_ARGS[opt["route_id"]] = constraints
        while len(_ROUTE_CACHE) > 200:
            _ROUTE_ARGS.pop(_ROUTE_CACHE.popitem(last=False)[0], None)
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
    return _guard(lambda: compare_options(get_city(), route_ids, world=world().snapshot(), cache=_ROUTE_CACHE))


@mcp.tool(
    description=(
        "Check whether a route calculated earlier (by its route_id) is still valid now: detects closed "
        "roads, suspended lines, large delays and constraints that are no longer met at the current "
        "simulation time. Returns status ok/delayed/changed/blocked with reasons, previous and current "
        "values, and active disruptions. Use it when the user asks whether a planned route still works."
    )
)
def check_route(
    route_id: Annotated[str, Field(description="A route_id returned earlier by calculate_route_options.")],
) -> dict[str, Any]:
    cached = _ROUTE_CACHE.get(route_id)
    if cached is None:
        return {"ok": False, "error": {"code": "unknown_route_id",
                                       "message": f"'{route_id}' was not calculated in this session; call calculate_route_options first."}}
    opt, scen = cached
    return _guard(lambda: check_route_engine(get_city(), route_id, opt, scen, _ROUTE_ARGS.get(route_id, {}),
                                             world=world().snapshot()))


# ---- Dashboard-only tool (meta audience=dashboard; the agent does not offer it to the LLM) ----

@mcp.tool(
    description=(
        "Control the simulation clock, scenario and disruptions (dashboard controls): play, pause, "
        "set_speed, advance, set_time, new_scenario, add_disruption, clear_disruptions. Returns the new "
        "simulation status."
    ),
    meta=DASHBOARD_ONLY,
)
def control_simulation(
    action: Annotated[Literal["status", "play", "pause", "set_speed", "advance", "set_time", "new_scenario", "add_disruption", "clear_disruptions"], Field(description="Clock, scenario or disruption action.")],
    speed: Annotated[int | None, Field(description="Simulated seconds per real second (1, 60, 300, 900).")] = None,
    minutes: Annotated[int | None, Field(description="Minutes to advance.")] = None,
    day: Annotated[str | None, Field(description="Day name for set_time.")] = None,
    time: Annotated[str | None, Field(description="HH:MM for set_time.")] = None,
    mode: Annotated[str | None, Field(description="Scenario mode for new_scenario: random, demo or test.")] = None,
    seed: Annotated[int | None, Field(description="Optional explicit seed for new_scenario in random mode.")] = None,
    kind: Annotated[str | None, Field(description="Disruption kind: road_closure, incident or line_suspension.")] = None,
    target: Annotated[str | None, Field(description="Road name or line id for a disruption.")] = None,
    factor: Annotated[float | None, Field(description="Incident travel-time factor (1.0-4.0).")] = None,
) -> dict[str, Any]:
    w = world()
    city = get_city()
    actions = {
        "status": lambda: w.status(),
        "play": lambda: w.play(speed),
        "pause": lambda: w.pause(),
        "set_speed": lambda: w.set_speed(speed if speed is not None else 60),
        "advance": lambda: w.advance(minutes if minutes is not None else 15),
        "set_time": lambda: w.set_time(day, time),
        "new_scenario": lambda: w.new_scenario(mode, seed),
        "add_disruption": lambda: w.add_disruption(kind or "", target or "", factor,
                                                   valid_roads={r.name for r in city.roads.values()},
                                                   valid_lines=set(city.lines)),
        "clear_disruptions": lambda: w.clear_disruptions(kind, target),
    }
    return _guard(lambda: {"ok": True, **actions[action]()})


# ---- Resources for the dashboard (not tools; not offered to the LLM) ----------------------

@mcp.resource("mova://city/map", name="city_map", description="City geometry for the dashboard map.",
              mime_type="application/json")
def city_map_resource() -> str:
    return json.dumps(map_payload(get_city()))


@mcp.resource("mova://simulation/context", name="simulation_context",
              description="Current simulation context for the dashboard header.", mime_type="application/json")
def simulation_context_resource() -> str:
    return json.dumps(simulation_context(get_city(), world().status()))


@mcp.resource("mova://traffic/current", name="traffic_current",
              description="Traffic factor per road edge at the current simulation time (dashboard map).",
              mime_type="application/json")
def traffic_resource() -> str:
    snap = world().snapshot()
    factors = road_factors(get_city(), snap)
    return json.dumps({"scenario": snap.describe(), "factors": factors,
                       "levels": {rid: level_for(f) for rid, f in factors.items()}})


def main() -> None:
    get_city()  # fail fast on invalid data
    world()     # start (or resume) the simulation session
    mcp.run()  # stdio transport


if __name__ == "__main__":
    main()
