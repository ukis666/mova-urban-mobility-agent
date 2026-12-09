"""Traffic conditions (Phase 1: one fixed, fictional snapshot)."""

from __future__ import annotations

from mova.domain.city import City
from mova.domain.locations import normalize


def level_for(factor: float) -> str:
    if factor < 1.15:
        return "light"
    if factor < 1.45:
        return "moderate"
    return "heavy"


def traffic_conditions(city: City, road_name: str | None = None) -> dict:
    by_name: dict[str, dict] = {}
    for road in city.roads.values():
        f = city.traffic_factor(road)
        entry = by_name.setdefault(road.name, {
            "road": road.name, "road_class": road.road_class, "traffic_level": level_for(f),
            "travel_time_factor": f, "extra_delay_percent": round((f - 1.0) * 100),
            "segments": [],
        })
        entry["segments"].append(f"{city.nodes[road.a].name} - {city.nodes[road.b].name}")
    roads = sorted(by_name.values(), key=lambda r: -r["travel_time_factor"])
    sim = city.simulation
    if road_name:
        q = normalize(road_name)
        matches = [r for r in roads if q in normalize(r["road"])]
        if not matches:
            return {"ok": False, "error": {"code": "unknown_road",
                                           "message": f"No road called '{road_name}' exists in the simulated city.",
                                           "known_roads": sorted(by_name)}}
        roads = matches
    return {
        "ok": True,
        "simulation_time": f"{sim['day']} {sim['time']}",
        "traffic_model": sim["traffic_model"],
        "roads": roads,
        "legend": {"light": "factor < 1.15", "moderate": "1.15-1.45", "heavy": ">= 1.45"},
        "notes": ["travel_time_factor multiplies car and bus travel time; metro is not affected by road traffic."],
    }
