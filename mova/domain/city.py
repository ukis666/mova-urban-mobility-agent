"""City network model: nodes, roads, transit lines, loaded from synthetic JSON data."""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from mova.config import DATA_DIR

DEFAULT_CITY_FILE = DATA_DIR / "sample_city.json"


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    x: float
    y: float
    district: str


@dataclass(frozen=True)
class Road:
    id: str
    name: str
    road_class: str
    a: str
    b: str
    length_m: float


@dataclass(frozen=True)
class TransitLine:
    id: str
    name: str
    mode: str  # "bus" | "metro"
    headway_min: float
    fare_credits: float
    dwell_min: float
    stops: tuple[str, ...]


@dataclass(frozen=True)
class Location:
    id: str
    node: str
    name: str
    kind: str
    aliases: tuple[str, ...]


@dataclass
class City:
    raw: dict
    nodes: dict[str, Node]
    roads: dict[str, Road]
    lines: dict[str, TransitLine]
    locations: dict[str, Location]
    adjacency: dict[str, list[tuple[str, Road]]] = field(default_factory=dict)

    # ---- helpers -------------------------------------------------------
    @property
    def simulation(self) -> dict:
        return self.raw["simulation"]

    @property
    def speeds(self) -> dict:
        return self.raw["speeds_m_per_min"]

    def road_between(self, a: str, b: str) -> Road | None:
        for nb, road in self.adjacency.get(a, []):
            if nb == b:
                return road
        return None

    def traffic_factor(self, road: Road) -> float:
        snap = self.raw["traffic_snapshot"]
        return float(snap["by_road_name"].get(road.name, snap["default"]))

    def validate(self) -> list[str]:
        """Return a list of validation problems (empty when the network is consistent)."""
        problems: list[str] = []
        for road in self.roads.values():
            for end in (road.a, road.b):
                if end not in self.nodes:
                    problems.append(f"road {road.id} references unknown node {end}")
        # connectivity of the road graph
        if self.nodes:
            start = next(iter(self.nodes))
            seen = {start}
            queue = deque([start])
            while queue:
                cur = queue.popleft()
                for nb, _ in self.adjacency.get(cur, []):
                    if nb not in seen:
                        seen.add(nb)
                        queue.append(nb)
            missing = set(self.nodes) - seen
            if missing:
                problems.append(f"road graph not connected; unreachable nodes: {sorted(missing)}")
        for line in self.lines.values():
            for s in line.stops:
                if s not in self.nodes:
                    problems.append(f"line {line.id} references unknown stop {s}")
            if line.mode == "bus":
                for a, b in zip(line.stops, line.stops[1:]):
                    if self.road_between(a, b) is None:
                        problems.append(f"bus line {line.id}: no road between consecutive stops {a} and {b}")
        for loc in self.locations.values():
            if loc.node not in self.nodes:
                problems.append(f"location {loc.id} references unknown node {loc.node}")
        return problems


def _distance(a: Node, b: Node) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def load_city(path: Path = DEFAULT_CITY_FILE) -> City:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    factor = float(raw["meta"].get("length_factor", 1.0))
    nodes = {n["id"]: Node(n["id"], n["name"], float(n["x"]), float(n["y"]), n.get("district", "")) for n in raw["nodes"]}
    roads: dict[str, Road] = {}
    for r in raw["roads"]:
        length = round(_distance(nodes[r["from"]], nodes[r["to"]]) * factor)
        roads[r["id"]] = Road(r["id"], r["name"], r["class"], r["from"], r["to"], float(length))
    lines = {
        ln["id"]: TransitLine(
            ln["id"], ln["name"], ln["mode"], float(ln["headway_min"]), float(ln["fare_credits"]),
            float(ln.get("dwell_min", 0.5)), tuple(ln["stops"]),
        )
        for ln in raw["transit_lines"]
    }
    locations = {
        loc["id"]: Location(loc["id"], loc["node"], loc["name"], loc["kind"], tuple(loc.get("aliases", [])))
        for loc in raw["locations"]
    }
    adjacency: dict[str, list[tuple[str, Road]]] = {nid: [] for nid in nodes}
    for road in roads.values():
        adjacency[road.a].append((road.b, road))
        adjacency[road.b].append((road.a, road))
    return City(raw=raw, nodes=nodes, roads=roads, lines=lines, locations=locations, adjacency=adjacency)


@lru_cache(maxsize=1)
def get_city() -> City:
    city = load_city()
    problems = city.validate()
    if problems:
        raise ValueError("Invalid city data: " + "; ".join(problems))
    return city


def metro_segment_length(city: City, a: str, b: str) -> float:
    """Metro track length between two stations: straight line times the city length factor."""
    factor = float(city.raw["meta"].get("length_factor", 1.0))
    return float(round(_distance(city.nodes[a], city.nodes[b]) * factor))


def map_payload(city: City) -> dict:
    """Geometry for the dashboard map (served via the MCP resource mova://city/map)."""
    return {
        "name": city.raw["meta"]["name"],
        "units": city.raw["meta"]["units"],
        "nodes": [vars(n) for n in city.nodes.values()],
        "roads": [
            {
                "id": r.id, "name": r.name, "class": r.road_class, "from": r.a, "to": r.b,
                "length_m": r.length_m, "traffic_factor": city.traffic_factor(r),
            }
            for r in city.roads.values()
        ],
        "transit_lines": [
            {"id": ln.id, "name": ln.name, "mode": ln.mode, "stops": list(ln.stops)} for ln in city.lines.values()
        ],
        "locations": [
            {"id": loc.id, "node": loc.node, "name": loc.name, "kind": loc.kind} for loc in city.locations.values()
        ],
    }
