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

PROFILES: dict[str, dict] = {
    "walk": {"label": "Walk only", "modes": {"walk"}},
    "car": {"label": "Private car", "modes": {"car"}},
    "bus": {"label": "Walk + Bus", "modes": {"walk", "bus"}},
    "metro": {"label": "Walk + Metro", "modes": {"walk", "metro"}},
    "bus_metro": {"label": "Walk + Bus + Metro", "modes": {"walk", "bus", "metro"}},
}
AVOIDABLE_MODES = {"car", "bus", "metro"}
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


def _neighbours(city: City, state: tuple, modes: set[str]):
    """Yield (next_state, Segment) transitions from a search state."""
    ctx = state[0]
    node = state[1]
    if ctx == "walk":
        walk_speed = float(city.speeds["walk"])
        for nb, road in city.adjacency[node]:
            yield ("walk", nb), Segment("walk", node, nb, distance_m=road.length_m,
                                        time_min=road.length_m / walk_speed, road=road.name)
        for line in city.lines.values():
            if line.mode in modes and node in line.stops:
                yield ("ride", node, line.id), Segment("board", node, node, line=line.id,
                                                      time_min=line.headway_min / 2.0, fare=line.fare_credits)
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
                    for u, v in zip(hop, hop[1:]):
                        road = city.road_between(u, v)
                        f = road.length_m / (_car_speed(city, road.road_class) * float(city.speeds["bus_factor_of_car"]))
                        free += f
                        t += f * city.traffic_factor(road)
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
            free = road.length_m / _car_speed(city, road.road_class)
            t = free * city.traffic_factor(road)
            yield ("car", nb), Segment("car", node, nb, distance_m=road.length_m, time_min=t,
                                       traffic_delay_min=t - free, road=road.name)


def _search(city: City, origin: str, dest: str, modes: set[str]) -> list[Segment] | None:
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
        for nxt, seg in _neighbours(city, item.state, modes):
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
                   "distance_m": 0.0, "time_min": s.time_min, "wait_min": s.time_min,
                   "fare_credits": s.fare, "traffic_delay_min": 0.0, "roads": []}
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
            parking = city.raw["car"]["parking_credits"]
            fuel = lg["distance_m"] / 1000.0 * float(city.raw["car"]["fuel_credits_per_km"])
            lg["fare_credits"] = round(fuel + float(parking.get(dest, parking["default"])), 2)
            lg["cost_breakdown"] = {"fuel_credits": round(fuel, 2),
                                    "parking_credits": float(parking.get(dest, parking["default"]))}
    return legs


def _exposure(delay: float, total: float, road_vehicle_min: float) -> tuple[str, str]:
    """Traffic exposure and reliability category (documented simulation estimate).

    ratio = traffic_delay_min / total_time_min
      no road-vehicle legs -> exposure 'none', reliability 'high'
      ratio < 0.10 -> 'low' / 'high';  ratio < 0.25 -> 'medium' / 'medium';  else 'high' / 'low'
    """
    if road_vehicle_min <= 0:
        return "none", "high"
    ratio = delay / total if total > 0 else 0.0
    if ratio < 0.10:
        return "low", "high"
    if ratio < 0.25:
        return "medium", "medium"
    return "high", "low"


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
) -> dict:
    """Compute route alternatives between two location IDs. Raises RoutingError on bad input."""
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
    notes: list[str] = []
    if "walk" in avoid:
        avoid.discard("walk")
        notes.append("Walking cannot be avoided entirely; use max_walking_m to limit it.")

    sim = city.simulation
    depart = parse_hhmm(sim["time"])
    deadline = parse_hhmm(arrive_by) if arrive_by else None
    if deadline is not None and deadline <= depart:
        raise RoutingError("invalid_constraint",
                           f"arrive_by {arrive_by} is not after the current simulation time {sim['time']}.")

    options: list[dict] = []
    seen: set[tuple] = set()
    for pid, prof in PROFILES.items():
        if prof["modes"] & avoid:
            continue
        segs = _search(city, o_loc.node, d_loc.node, prof["modes"])
        if segs is None:
            continue
        legs = _build_legs(city, segs, d_loc.node)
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
        exposure, reliability = _exposure(delay, total, road_vehicle_min)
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
            "departure_time": sim["time"],
            "arrival_time": fmt_hhmm(arrival_min),
            "fare_credits": fare,
            "walking_distance_m": walking,
            "transfers": transfers,
            "traffic_delay_min": round(delay, 1),
            "traffic_exposure": exposure,
            "reliability": reliability,
            "constraints": checks,
            "satisfies_all_constraints": all(c["satisfied"] for c in checks.values()),
            "legs": legs,
        })
    if not options:
        raise RoutingError("no_route", "No feasible route exists with the allowed modes.",
                           avoided_modes=sorted(avoid))
    options.sort(key=lambda o: (o["total_time_min"], o["fare_credits"]))
    valid = [o for o in options if o["satisfies_all_constraints"]]

    def pick(key, pool):
        return min(pool, key=key)["route_id"] if pool else None

    summary = {
        "fastest_route_id": pick(lambda o: (o["total_time_min"], o["fare_credits"]), options),
        "cheapest_route_id": pick(lambda o: (o["fare_credits"], o["total_time_min"]), options),
        "fewest_transfers_route_id": pick(lambda o: (o["transfers"], o["total_time_min"]), options),
        "least_traffic_exposure_route_id": pick(lambda o: (o["traffic_delay_min"], o["total_time_min"]), options),
        "route_ids_satisfying_all_constraints": [o["route_id"] for o in valid],
        "fastest_valid_route_id": pick(lambda o: (o["total_time_min"], o["fare_credits"]), valid),
        "cheapest_valid_route_id": pick(lambda o: (o["fare_credits"], o["total_time_min"]), valid),
    }
    return {
        "ok": True,
        "origin": {"location_id": o_loc.id, "name": o_loc.name},
        "destination": {"location_id": d_loc.id, "name": d_loc.name},
        "simulation_time": f"{sim['day']} {sim['time']}",
        "options": options,
        "summary": summary,
        "units": {"time": "minutes", "distance": "metres", "fare": "simulated credits"},
        "notes": notes + [
            "All values are simulation estimates from the deterministic route engine.",
            "reliability/traffic_exposure: ratio = traffic_delay_min / total_time_min; "
            "<0.10 low exposure (high reliability), <0.25 medium, otherwise high exposure (low reliability).",
        ],
    }


def compare_options(city: City, route_ids: list[str]) -> dict:
    """Compare previously computed route options (route IDs are deterministic and recomputable)."""
    if not route_ids or len(route_ids) < 2:
        raise RoutingError("invalid_arguments", "Provide at least two route_ids from calculate_route_options.")
    rows: list[dict] = []
    for rid in route_ids:
        parts = rid.split(":")
        if len(parts) != 4 or parts[0] != "rt" or parts[3] not in PROFILES:
            raise RoutingError("unknown_route_id", f"'{rid}' is not a route_id returned by calculate_route_options.")
        result = calculate_options(city, parts[1], parts[2])
        match = next((o for o in result["options"] if o["route_id"] == rid), None)
        if match is None:
            raise RoutingError("unknown_route_id",
                               f"'{rid}' was merged with an identical option; use the route_ids listed by calculate_route_options.")
        rows.append({k: match[k] for k in ("route_id", "label", "modes", "total_time_min", "arrival_time",
                                           "fare_credits", "walking_distance_m", "transfers",
                                           "traffic_delay_min", "traffic_exposure", "reliability")})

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
        },
        "units": {"time": "minutes", "distance": "metres", "fare": "simulated credits"},
    }
    if len(rows) == 2:
        a, b = rows
        out["difference_first_minus_second"] = {
            "time_min": round(a["total_time_min"] - b["total_time_min"], 1),
            "fare_credits": round(a["fare_credits"] - b["fare_credits"], 2),
            "walking_m": a["walking_distance_m"] - b["walking_distance_m"],
            "transfers": a["transfers"] - b["transfers"],
        }
    return out
