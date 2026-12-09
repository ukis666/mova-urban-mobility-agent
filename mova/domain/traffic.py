"""Traffic conditions for a world snapshot (time-dependent, seeded; see traffic_model.py)."""

from __future__ import annotations

from mova.domain.city import City
from mova.domain.locations import normalize
from mova.domain.world import Snapshot

LEVELS = {"light": "factor < 1.15", "moderate": "1.15-1.45", "heavy": ">= 1.45"}


def level_for(factor: float) -> str:
    if factor < 1.15:
        return "light"
    if factor < 1.45:
        return "moderate"
    return "heavy"


def road_factors(city: City, world: Snapshot) -> dict[str, float]:
    """Factor per road edge ID (for the dashboard map)."""
    return {r.id: world.factor(r.name, r.road_class) for r in city.roads.values()}


def traffic_conditions(city: City, world: Snapshot, road_name: str | None = None) -> dict:
    by_name: dict[str, dict] = {}
    for road in city.roads.values():
        if road.name in by_name:
            continue
        info = world.model.explain(road.name, road.road_class, world.day, world.minute)
        info["travel_time_factor"] = world.factor(road.name, road.road_class)  # incl. incidents
        by_name[road.name] = {
            "road": road.name, "road_class": road.road_class,
            "traffic_level": level_for(info["travel_time_factor"]),
            "travel_time_factor": info["travel_time_factor"],
            "baseline_factor": info["baseline_factor"],
            "change_vs_baseline_percent": info["change_vs_baseline_percent"],
            "extra_delay_percent": round((info["travel_time_factor"] - 1.0) * 100),
            "active_profiles": info["active_profiles"],
        }
        if road.name in world.closed_roads:
            by_name[road.name]["closed"] = True
            by_name[road.name]["traffic_level"] = "closed"
    roads = sorted(by_name.values(), key=lambda r: -r["travel_time_factor"])
    if road_name:
        q = normalize(road_name)
        matches = [r for r in roads if q in normalize(r["road"])]
        if not matches:
            return {"ok": False, "error": {"code": "unknown_road",
                                           "message": f"No road called '{road_name}' exists in the simulated city.",
                                           "known_roads": sorted(by_name)}}
        roads = matches
    else:
        roads = roads[:12]  # busiest roads; ask for a specific road for the others
    return {
        "ok": True,
        "scenario": world.describe(),
        "simulation_time": f"{world.day_name} {world.time}",
        "roads": roads,
        "service_alerts": [d["description"] for d in world.describe().get("disruptions", [])] or "none",
        "legend": LEVELS,
        "notes": ["travel_time_factor multiplies car and bus travel time (1.0 = free flow); metro is not "
                  "affected by road traffic.",
                  "Fictional simulation profiles: baseline x day/time profile x bounded seeded variation."],
    }
