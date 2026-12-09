"""Simulation context (Phase 1: fixed scenario; clock controls arrive in Phase 3)."""

from __future__ import annotations

from mova.domain.city import City


def simulation_context(city: City) -> dict:
    sim = city.simulation
    home = next(loc for loc in city.locations.values() if loc.kind == "home")
    return {
        "ok": True,
        "day": sim["day"],
        "day_type": sim["day_type"],
        "time": sim["time"],
        "scenario_id": sim["scenario_id"],
        "seed": sim["seed"],
        "traffic_model": sim["traffic_model"],
        "home_location_id": home.id,
        "home_name": home.name,
        "available_modes": ["walk", "car", "bus", "metro"],
        "transit_lines": [{"id": ln.id, "name": ln.name, "mode": ln.mode, "headway_min": ln.headway_min,
                           "fare_credits": ln.fare_credits} for ln in city.lines.values()],
        "fare_unit": "simulated credits",
    }
