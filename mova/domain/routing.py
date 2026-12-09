"""Deterministic multimodal route planner (walk, car, bus, metro).

Each *mode profile* restricts which modes may be used; a time-minimising Dijkstra search runs on
a state graph (node x travel context) for every profile. Distinct results become route options.
All numbers are simulation estimates computed here - never by the LLM.
"""

from __future__ import annotations

import heapq
import itertools
import math
import re
from dataclasses import dataclass, field

from mova.domain.city import City, metro_segment_length
from mova.domain.economics import apply_fares, car_costs, headway_at, leg_delay_risk, reliability_for
from mova.domain.traffic_model import DAYS, MIN_PER_DAY, min_to_hhmm
from mova.domain.world import Snapshot

PROFILES: dict[str, dict] = {
    "walk": {"label": "Walk only", "modes": {"walk"}},
    "car": {"label": "Private car", "modes": {"car"}},
    "bus": {"label": "Walk + Bus", "modes": {"walk", "bus"}},
    "metro": {"label": "Walk + Metro", "modes": {"walk", "metro"}},
    "bus_metro": {"label": "Walk + Bus + Metro", "modes": {"walk", "bus", "metro"}},
}
AVOIDABLE_MODES = {"car", "bus", "metro"}
# Optional stated preference -> summary key used for best_match_route_id (among feasible options).
PREFERENCES = {
    "fastest": "fastest_valid_route_id", "cheapest": "cheapest_valid_route_id",
    "cheapest_motorised": "cheapest_motorised_valid_route_id", "most_reliable": "most_reliable_valid_route_id",
    "fewest_transfers": "fewest_transfers_valid_route_id", "least_walking": "least_walking_valid_route_id",
    "least_traffic": "least_traffic_exposure_valid_route_id",
}
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class RoutingError(Exception):
    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra

    def as_result(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message, **self.extra}}


@dataclass
class Segment:
    kind: str  # walk | car | board | ride | alight
    frm: str
    to: str
    line: str | None = None
    distance_m: float = 0.0
    time_min: float = 0.0
    fare: float = 0.0
    traffic_delay_min: float = 0.0
    road: str | None = None
    via: tuple[str, ...] = ()          # intermediate road nodes passed (bus rides)
    headway: float = 0.0               # effective headway at boarding (board segments)
    roads: tuple[str, ...] = ()        # road names passed (bus rides)


@dataclass(order=True)
class _QItem:
    time: float
    tie: int
    state: tuple = field(compare=False)


def parse_hhmm(value: str) -> int:
    m = _TIME_RE.match(value.strip())
    if not m:
        raise RoutingError("invalid_constraint", f"Time '{value}' is not in HH:MM 24-hour format.")
    return int(m.group(1)) * 60 + int(m.group(2))


def fmt_hhmm(minutes: float) -> str:
    total = int(math.ceil(minutes - 1e-9)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _car_speed(city: City, road_class: str) -> float:
    return float(city.speeds["car"][road_class])


def _neighbours(city: City, state: tuple, modes: set[str], world: Snapshot, t_now: float):
    """Yield (next_state, Segment) transitions from a search state.

    Road traffic is time-dependent: each road's factor is taken at the moment the vehicle enters it
    (`t_now` minutes after departure, plus the time already spent on a multi-edge bus hop)."""
    ctx = state[0]
    node = state[1]
    if ctx == "walk":
        walk_speed = float(city.speeds["walk"])
        for nb, road in city.adjacency[node]:
            yield ("walk", nb), Segment("walk", node, nb, distance_m=road.length_m,
                                        time_min=road.length_m / walk_speed, road=road.name)
        for line in city.lines.values():
            if line.mode in modes and node in line.stops and line.id not in world.suspended_lines:
                total = world.minute + int(t_now)
                hw = headway_at(city, line.headway_min, (world.day + total // MIN_PER_DAY) % 7, total % MIN_PER_DAY)
                if hw is None:  # no service at this time (night)
                    continue
                yield ("ride", node, line.id), Segment("board", node, node, line=line.id, time_min=hw / 2.0,
                                                      fare=line.fare_credits, headway=hw)
    elif ctx == "ride":
        line = city.lines[state[2]]
        idx = line.stops.index(node)
        for j in (idx - 1, idx + 1):
            if 0 <= j < len(line.stops):
                nxt = line.stops[j]
                if line.mode == "bus":
                    hop = line.segments[min(idx, j)]
                    hop = hop if j > idx else tuple(reversed(hop))
                    free = t = dist = 0.0
                    names: list[str] = []
                    hop_roads = [city.road_between(u, v) for u, v in zip(hop, hop[1:])]
                    if any(r.name in world.closed_roads for r in hop_roads):
                        continue  # bus cannot pass a closed road (no diversion modelled)
                    for u, v in zip(hop, hop[1:]):
                        road = city.road_between(u, v)
                        f = road.length_m / (_car_speed(city, road.road_class) * float(city.speeds["bus_factor_of_car"]))
                        free += f
                        t += f * world.factor(road.name, road.road_class, t_now + t)
                        dist += road.length_m
                        if road.name not in names:
                            names.append(road.name)
                    seg = Segment("ride", node, nxt, line=line.id, distance_m=dist,
                                  time_min=t + line.dwell_min, traffic_delay_min=t - free,
                                  via=tuple(hop[1:-1]), roads=tuple(names))
                else:  # metro: independent of road traffic
                    dist = metro_segment_length(city, node, nxt)
                    seg = Segment("ride", node, nxt, line=line.id, distance_m=dist,
                                  time_min=dist / float(city.speeds["metro"]) + line.dwell_min)
                yield ("ride", nxt, line.id), seg
        yield ("walk", node), Segment("alight", node, node, line=line.id)
    elif ctx == "car":
        for nb, road in city.adjacency[node]:
            if road.name in world.closed_roads:
                continue
            free = road.length_m / _car_speed(city, road.road_class)
            t = free * world.factor(road.name, road.road_class, t_now)
            yield ("car", nb), Segment("car", node, nb, distance_m=road.length_m, time_min=t,
                                       traffic_delay_min=t - free, road=road.name)


def evaluate_car_path(city: City, world: Snapshot, path: list[str], dest_node: str | None = None) -> dict:
    """Re-evaluate a fixed car node path on a world snapshot (time, delay, fuel and costs).

    Used to compare the same road route under different traffic states (monotonicity) and to
    re-check a previously chosen route after traffic changed."""
    free = t = dist = 0.0
    closed = sorted({city.road_between(u, v).name for u, v in zip(path, path[1:])} & world.closed_roads)
    for u, v in zip(path, path[1:]):
        road = city.road_between(u, v)
        f = road.length_m / _car_speed(city, road.road_class)
        free += f
        t += f * world.factor(road.name, road.road_class, t)
        dist += road.length_m
    car = car_costs(city, dist, t - free, dest_node or path[-1])
    return {"driving_min": round(t, 1), "traffic_delay_min": round(t - free, 1), "distance_m": round(dist),
            "fuel_l": car["fuel_l"], "cost_credits": car["total_credits"], "cost_breakdown": car["cost_breakdown"],
            "closed_roads_on_path": closed, "revision": world.revision}


def _search(city: City, origin: str, dest: str, modes: set[str], world: Snapshot) -> list[Segment] | None:
    start = ("car", origin) if modes == {"car"} else ("walk", origin)
    goal = ("car", dest) if modes == {"car"} else ("walk", dest)
    counter = itertools.count()
    best: dict[tuple, float] = {start: 0.0}
    prev: dict[tuple, tuple[tuple, Segment]] = {}
    heap = [_QItem(0.0, next(counter), start)]
    while heap:
        item = heapq.heappop(heap)
        if item.time > best.get(item.state, math.inf) + 1e-9:
            continue
        if item.state == goal:
            segs: list[Segment] = []
            cur = goal
            while cur != start:
                p, seg = prev[cur]
                segs.append(seg)
                cur = p
            return list(reversed(segs))
        for nxt, seg in _neighbours(city, item.state, modes, world, item.time):
            # tiny fare tie-breaker keeps results deterministic between equal-time paths
            nt = item.time + seg.time_min + seg.fare * 1e-6
            if nt < best.get(nxt, math.inf) - 1e-12:
                best[nxt] = nt
                prev[nxt] = (item.state, seg)
                heapq.heappush(heap, _QItem(nt, next(counter), nxt))
    return None


def _build_legs(city: City, segs: list[Segment], dest: str) -> list[dict]:
    legs: list[dict] = []
    cur: dict | None = None

    def close():
        nonlocal cur
        if cur is not None:
            cur["distance_m"] = round(cur["distance_m"])
            cur["time_min"] = round(cur["time_min"], 1)
            cur["traffic_delay_min"] = round(cur["traffic_delay_min"], 1)
            cur["fare_credits"] = round(cur["fare_credits"], 2)
            cur["to_name"] = city.nodes[cur["to"]].name
            legs.append(cur)
        cur = None

    for s in segs:
        if s.kind in ("walk", "car"):
            if cur is None or cur["mode"] != s.kind:
                close()
                cur = {"mode": s.kind, "line": None, "line_name": None, "from": s.frm,
                       "from_name": city.nodes[s.frm].name, "to": s.to, "path": [s.frm],
                       "distance_m": 0.0, "time_min": 0.0, "wait_min": 0.0, "fare_credits": 0.0,
                       "traffic_delay_min": 0.0, "roads": []}
            cur["to"] = s.to
            cur["path"].append(s.to)
            cur["distance_m"] += s.distance_m
            cur["time_min"] += s.time_min
            cur["traffic_delay_min"] += s.traffic_delay_min
            if s.road and s.road not in cur["roads"]:
                cur["roads"].append(s.road)
        elif s.kind == "board":
            close()
            line = city.lines[s.line]
            cur = {"mode": line.mode, "line": line.id, "line_name": line.name, "from": s.frm,
                   "from_name": city.nodes[s.frm].name, "to": s.frm, "path": [s.frm],
                   "distance_m": 0.0, "time_min": s.time_min, "wait_min": round(s.time_min, 1),
                   "headway_min": s.headway, "fare_credits": 0.0, "traffic_delay_min": 0.0, "roads": []}
        elif s.kind == "ride":
            cur["to"] = s.to
            cur["path"].extend(s.via)
            cur["path"].append(s.to)
            cur.setdefault("stops", [cur["from"]]).append(s.to)
            cur["distance_m"] += s.distance_m
            cur["time_min"] += s.time_min
            cur["traffic_delay_min"] += s.traffic_delay_min
            for name in (s.roads or ((s.road,) if s.road else ())):
                if name not in cur["roads"]:
                    cur["roads"].append(name)
        elif s.kind == "alight":
            close()
    close()
    # drop empty walk legs (zero length) that can appear at boundaries
    legs = [lg for lg in legs if not (lg["mode"] == "walk" and lg["distance_m"] == 0)]
    for lg in legs:
        if lg["mode"] == "car":
            car = car_costs(city, lg["distance_m"], lg["traffic_delay_min"], dest)
            lg["driving_min"] = lg["time_min"]
            lg["origin_access_min"] = car["origin_access_min"]
            lg["parking_access_min"] = car["parking_access_min"]
            lg["time_min"] = round(lg["driving_min"] + car["origin_access_min"] + car["parking_access_min"], 1)
            lg["fare_credits"] = car["total_credits"]
            lg["cost_breakdown"] = car["cost_breakdown"]
            lg["fuel_l"] = car["fuel_l"]
            lg["parking_kind"] = car["parking_kind"]
    apply_fares(city, legs)
    for lg in legs:
        lg["delay_risk_min"] = round(leg_delay_risk(city, lg), 1)
    return legs


def _exposure(delay: float, total: float, road_vehicle_min: float) -> str:
    """Traffic exposure category: ratio = traffic_delay_min / total_time_min (simulation estimate).
    No road-vehicle legs -> 'none'; ratio < 0.10 'low'; < 0.25 'medium'; otherwise 'high'."""
    if road_vehicle_min <= 0:
        return "none"
    ratio = delay / total if total > 0 else 0.0
    if ratio < 0.10:
        return "low"
    if ratio < 0.25:
        return "medium"
    return "high"


def calculate_options(
    city: City,
    origin_id: str,
    destination_id: str,
    *,
    max_fare_credits: float | None = None,
    max_walking_m: float | None = None,
    max_transfers: int | None = None,
    arrive_by: str | None = None,
    avoid_modes: list[str] | None = None,
    preference: str | None = None,
    world: Snapshot,
    departure_time: str | None = None,
    departure_day: str | None = None,
) -> dict:
    """Compute route alternatives between two location IDs on one world snapshot.

    `departure_time` / `departure_day` evaluate the same scenario at another time (what-if);
    by default the snapshot's current simulation time is used. Raises RoutingError on bad input."""
    for lid, role in ((origin_id, "origin"), (destination_id, "destination")):
        if lid not in city.locations:
            raise RoutingError(
                "unknown_location_id",
                f"'{lid}' is not a valid {role} location ID. Call resolve_location first and use its location_id.",
                valid_example="loc_home",
            )
    o_loc, d_loc = city.locations[origin_id], city.locations[destination_id]
    if o_loc.node == d_loc.node:
        raise RoutingError("same_location", f"Origin and destination are the same place ({o_loc.name}).")
    if max_fare_credits is not None and max_fare_credits < 0:
        raise RoutingError("invalid_constraint", "max_fare_credits cannot be negative.", value=max_fare_credits)
    if max_walking_m is not None and max_walking_m < 0:
        raise RoutingError("invalid_constraint", "max_walking_m cannot be negative.", value=max_walking_m)
    if max_transfers is not None and max_transfers < 0:
        raise RoutingError("invalid_constraint", "max_transfers cannot be negative.", value=max_transfers)
    avoid = {m.strip().lower() for m in (avoid_modes or []) if m and m.strip()}
    unknown_modes = avoid - AVOIDABLE_MODES - {"walk"}
    if unknown_modes:
        raise RoutingError("invalid_constraint", f"Unknown mode(s) to avoid: {sorted(unknown_modes)}.",
                           allowed=sorted(AVOIDABLE_MODES))
    if preference is not None and preference not in PREFERENCES:
        raise RoutingError("invalid_constraint", f"Unknown preference '{preference}'.", allowed=sorted(PREFERENCES))
    notes: list[str] = []
    if "walk" in avoid:
        avoid.discard("walk")
        notes.append("Walking cannot be avoided entirely; use max_walking_m to limit it.")

    what_if = departure_time is not None or departure_day is not None
    if departure_day is not None:
        names = {d.lower(): i for i, d in enumerate(DAYS)}
        if departure_day.strip().lower() not in names:
            raise RoutingError("invalid_constraint", f"departure_day must be one of {list(DAYS)}.")
        world = world.at(day=names[departure_day.strip().lower()])
    if departure_time is not None:
        world = world.at(minute=parse_hhmm(departure_time))
    depart = world.minute
    deadline = parse_hhmm(arrive_by) if arrive_by else None
    if deadline is not None and deadline <= depart:
        raise RoutingError("invalid_constraint",
                           f"arrive_by {arrive_by} is not after the departure time {world.time}.")

    options: list[dict] = []
    seen: set[tuple] = set()
    for pid, prof in PROFILES.items():
        if prof["modes"] & avoid:
            continue
        segs = _search(city, o_loc.node, d_loc.node, prof["modes"], world)
        if segs is None:
            continue
        legs = _build_legs(city, segs, d_loc.node)
        if legs:  # name the trip ends after the locations the user asked for (a node may host several)
            legs[0]["from_name"] = o_loc.name
            legs[-1]["to_name"] = d_loc.name
        sig = tuple((lg["mode"], lg["line"], lg["from"], lg["to"]) for lg in legs)
        if sig in seen:
            continue
        seen.add(sig)
        total = sum(lg["time_min"] for lg in legs)
        fare = round(sum(lg["fare_credits"] for lg in legs), 2)
        walking = round(sum(lg["distance_m"] for lg in legs if lg["mode"] == "walk"))
        transit_legs = [lg for lg in legs if lg["mode"] in ("bus", "metro")]
        transfers = max(0, len(transit_legs) - 1)
        delay = sum(lg["traffic_delay_min"] for lg in legs)
        road_vehicle_min = sum(lg["time_min"] for lg in legs if lg["mode"] in ("bus", "car"))
        exposure = _exposure(delay, total, road_vehicle_min)
        risk = round(sum(lg["delay_risk_min"] for lg in legs), 1)
        reliability = reliability_for(city, risk, total)
        cost_breakdown: dict[str, float] = {}
        for lg in legs:
            for k, v in (lg.get("cost_breakdown") or {}).items():
                cost_breakdown[k] = round(cost_breakdown.get(k, 0.0) + v, 2)
        modes_used = sorted({lg["mode"] for lg in legs})
        label = " + ".join(
            (lg["line_name"].split(" (")[0] if lg["line"] else lg["mode"].capitalize()) for lg in legs
        ) if legs else prof["label"]
        arrival_min = depart + total
        checks: dict[str, dict] = {}
        if max_fare_credits is not None:
            checks["max_fare_credits"] = {"limit": max_fare_credits, "value": fare, "satisfied": fare <= max_fare_credits + 1e-9}
        if max_walking_m is not None:
            checks["max_walking_m"] = {"limit": max_walking_m, "value": walking, "satisfied": walking <= max_walking_m}
        if max_transfers is not None:
            checks["max_transfers"] = {"limit": max_transfers, "value": transfers, "satisfied": transfers <= max_transfers}
        if deadline is not None:
            checks["arrive_by"] = {"limit": arrive_by, "value": fmt_hhmm(arrival_min),
                                   "satisfied": math.ceil(arrival_min - 1e-9) <= deadline}
        options.append({
            "route_id": f"rt:{origin_id}:{destination_id}:{pid}",
            "label": label,
            "modes": modes_used,
            "total_time_min": round(total, 1),
            "departure_time": world.time,
            "arrival_time": fmt_hhmm(arrival_min),
            "fare_credits": fare,
            "cost_breakdown": cost_breakdown,
            "walking_distance_m": walking,
            "transfers": transfers,
            "traffic_delay_min": round(delay, 1),
            "traffic_exposure": exposure,
            "delay_risk_min": risk,
            "reliability": reliability,
            "constraints": checks,
            "satisfies_all_constraints": all(c["satisfied"] for c in checks.values()),
            "legs": legs,
        })
    if not options:
        raise RoutingError("no_route", "No route exists with the allowed modes at this time "
                           "(public transport does not run between 00:30 and 05:30).",
                           avoided_modes=sorted(avoid), departure_time=world.time)
    options.sort(key=lambda o: (o["total_time_min"], o["fare_credits"]))
    valid = [o for o in options if o["satisfies_all_constraints"]]

    def pick(key, pool):
        return min(pool, key=key)["route_id"] if pool else None

    keys = {
        "fastest": lambda o: (o["total_time_min"], o["fare_credits"]),
        "cheapest": lambda o: (o["fare_credits"], o["total_time_min"]),
        "most_reliable": lambda o: (o["delay_risk_min"], o["total_time_min"]),
        "fewest_transfers": lambda o: (o["transfers"], o["total_time_min"]),
        "least_walking": lambda o: (o["walking_distance_m"], o["total_time_min"]),
        "least_traffic_exposure": lambda o: (o["traffic_delay_min"], o["total_time_min"]),
    }
    motorised = [o for o in options if o["modes"] != ["walk"]]
    summary: dict = {}
    for name, key in keys.items():
        summary[f"{name}_route_id"] = pick(key, options)
    summary["cheapest_motorised_route_id"] = pick(keys["cheapest"], motorised)
    summary["cheapest_transit_route_id"] = pick(keys["cheapest"], [o for o in options if set(o["modes"]) & {"bus", "metro"}])
    summary["route_ids_satisfying_all_constraints"] = [o["route_id"] for o in valid]
    for name, key in keys.items():
        summary[f"{name}_valid_route_id"] = pick(key, valid)
    summary["cheapest_motorised_valid_route_id"] = pick(keys["cheapest"], [o for o in valid if o in motorised])
    summary["feasible_option_count"] = len(valid)
    if preference:
        summary["preference"] = preference
        summary["best_match_route_id"] = summary[PREFERENCES[preference]]
    if not valid:
        notes.append("No option satisfies all stated constraints; see violated constraints per option.")
    return {
        "ok": True,
        "origin": {"location_id": o_loc.id, "name": o_loc.name},
        "destination": {"location_id": d_loc.id, "name": d_loc.name},
        "simulation_time": f"{world.day_name} {world.time}",
        "scenario": {**world.describe(), "what_if": what_if},
        "options": options,
        "summary": summary,
        "units": {"time": "minutes", "distance": "metres", "fare": "simulated credits"},
        "notes": notes + [
            "fare_credits is the total trip cost: transit fares (with transfer discounts) or car costs "
            "(base fuel + congestion fuel + operating cost + parking); see cost_breakdown.",
            "delay_risk_min is a simulation estimate of possible extra minutes, not a guarantee.",
            "All values are simulation estimates from the deterministic route engine.",
            "Road traffic is evaluated at the time each road is entered (scenario revision above).",
            "traffic_exposure: traffic_delay_min / total_time_min <0.10 low, <0.25 medium, else high; "
            "reliability: delay_risk_min / total_time_min <0.05 high, <0.15 medium, else low.",
        ],
    }


def compare_options(city: City, route_ids: list[str], *, world: Snapshot,
                    cache: dict[str, tuple[dict, dict]] | None = None) -> dict:
    """Compare route options by route_id.

    Options computed earlier are taken from `cache` (route_id -> (option, scenario)) so the
    comparison uses exactly the values the user already saw, on the revision they were computed
    on. Unknown IDs are recomputed on the current snapshot."""
    if not route_ids or len(route_ids) < 2:
        raise RoutingError("invalid_arguments", "Provide at least two route_ids from calculate_route_options.")
    rows: list[dict] = []
    revisions: set[str] = set()
    for rid in route_ids:
        parts = rid.split(":")
        if len(parts) != 4 or parts[0] != "rt" or parts[3] not in PROFILES:
            raise RoutingError("unknown_route_id", f"'{rid}' is not a route_id returned by calculate_route_options.")
        if cache and rid in cache:
            match, scen = cache[rid]
        else:
            result = calculate_options(city, parts[1], parts[2], world=world)
            match = next((o for o in result["options"] if o["route_id"] == rid), None)
            scen = result["scenario"]
        revisions.add(scen["revision"])
        if match is None:
            raise RoutingError("unknown_route_id",
                               f"'{rid}' was merged with an identical option; use the route_ids listed by calculate_route_options.")
        rows.append({k: match[k] for k in ("route_id", "label", "modes", "total_time_min", "arrival_time",
                                           "fare_credits", "walking_distance_m", "transfers",
                                           "traffic_delay_min", "traffic_exposure", "delay_risk_min",
                                           "reliability", "cost_breakdown")})

    def best(key):
        return min(rows, key=key)["route_id"]

    out = {
        "ok": True,
        "compared": rows,
        "best_by": {
            "time": best(lambda r: (r["total_time_min"], r["fare_credits"])),
            "fare": best(lambda r: (r["fare_credits"], r["total_time_min"])),
            "walking": best(lambda r: (r["walking_distance_m"], r["total_time_min"])),
            "transfers": best(lambda r: (r["transfers"], r["total_time_min"])),
            "traffic_exposure": best(lambda r: (r["traffic_delay_min"], r["total_time_min"])),
            "reliability": best(lambda r: (r["delay_risk_min"], r["total_time_min"])),
        },
        "units": {"time": "minutes", "distance": "metres", "fare": "simulated credits"},
        "revisions": sorted(revisions),
    }
    if len(revisions) > 1:
        out["warning"] = "These options were computed on different traffic states (revisions); recalculate to compare like with like."
    if len(rows) == 2:
        a, b = rows
        out["difference_first_minus_second"] = {
            "time_min": round(a["total_time_min"] - b["total_time_min"], 1),
            "fare_credits": round(a["fare_credits"] - b["fare_credits"], 2),
            "walking_m": a["walking_distance_m"] - b["walking_distance_m"],
            "transfers": a["transfers"] - b["transfers"],
        }
    return out


def check_route(city: City, route_id: str, previous: dict, previous_scenario: dict, args: dict, *,
                world: Snapshot, delay_tolerance: float = 0.15) -> dict:
    """Re-validate a previously calculated route on the current world state (brief §13.7).

    The same journey (same legs) is checked for blocking disruptions (closed road on a car or bus
    leg, suspended line); the same mode profile is recalculated now with the same constraints to
    report the current time, arrival and cost. Status: "ok", "delayed" (more than
    `delay_tolerance` slower, or a constraint now violated), "changed" (the engine now uses a
    different path for this option) or "blocked"."""
    parts = route_id.split(":")
    blocked: list[str] = []
    for leg in previous.get("legs", []):
        if leg["mode"] in ("car", "bus"):
            for road in leg.get("roads", []):
                if road in world.closed_roads:
                    blocked.append(f"{road} is closed ({leg['mode']} leg)")
        if leg.get("line") and leg["line"] in world.suspended_lines:
            blocked.append(f"line {leg['line']} is suspended")
    blocked = list(dict.fromkeys(blocked))
    keep = {k: v for k, v in args.items() if k in ("max_fare_credits", "max_walking_m", "max_transfers",
                                                   "arrive_by", "avoid_modes")}
    current_opt = None
    current_scen = None
    note = None
    try:
        now = calculate_options(city, parts[1], parts[2], world=world, **keep)
        current_scen = now["scenario"]
        current_opt = next((o for o in now["options"] if o["route_id"] == route_id), None)
        best = {k: now["summary"].get(k) for k in ("fastest_valid_route_id", "cheapest_valid_route_id",
                                                   "fastest_route_id", "cheapest_route_id")}
    except RoutingError as exc:
        best = {}
        note = exc.message
    same_path = bool(current_opt) and [(l["mode"], l["line"], l["from"], l["to"]) for l in current_opt["legs"]] == \
        [(l["mode"], l["line"], l["from"], l["to"]) for l in previous.get("legs", [])]
    reasons = list(blocked)
    if blocked:
        status = "blocked"
    elif current_opt is None:
        status = "blocked"
        reasons.append("this option is no longer available at the current time")
    else:
        status = "ok"
        if not same_path:
            status = "changed"
            reasons.append("the engine now uses a different path for this option")
        if current_opt["total_time_min"] > previous["total_time_min"] * (1 + delay_tolerance):
            status = "delayed"
            reasons.append(f"travel time rose from {previous['total_time_min']} to {current_opt['total_time_min']} min")
        if previous.get("satisfies_all_constraints") and not current_opt["satisfies_all_constraints"]:
            status = "delayed"
            reasons.append("a stated constraint is no longer met")

    def brief(o):
        return None if o is None else {k: o[k] for k in ("label", "total_time_min", "arrival_time", "fare_credits",
                                                          "satisfies_all_constraints")}

    out = {
        "ok": True, "route_id": route_id, "status": status, "still_valid": status in ("ok",),
        "reasons": reasons,
        "previous": {**brief(previous), "revision": previous_scenario.get("revision")},
        "current": None if status == "blocked" or current_opt is None else {**brief(current_opt), "revision": current_scen["revision"]},
        "active_disruptions": [d["description"] for d in world.describe().get("disruptions", [])],
        "current_best_route_ids": best,
        "advice": ("The route is still valid." if status == "ok" else
                   "Do not quote numbers yet: call calculate_route_options with the replan_with arguments to get "
                   "the new options, then recommend one."),
    }
    if status != "ok":
        out["replan_with"] = {"origin_id": parts[1], "destination_id": parts[2], **keep}
    if note:
        out["note"] = note
    return out
