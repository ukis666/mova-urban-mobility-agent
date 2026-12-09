"""Simulation context for a world snapshot (day, time, scenario, seed, revision)."""

from __future__ import annotations

from mova.domain.city import City


def simulation_context(city: City, status: dict) -> dict:
    home = city.locations["loc_home"]
    return {
        "ok": True,
        **status,
        "home_location_id": home.id,
        "home_name": home.name,
        "available_modes": ["walk", "car", "bus", "metro"],
        "transit_lines": [{"id": ln.id, "name": ln.name, "mode": ln.mode, "headway_min": ln.headway_min,
                           "fare_credits": ln.fare_credits} for ln in city.lines.values()],
        "fare_unit": "simulated credits",
        "traffic_model": "time-dependent seeded profiles (fictional): road baseline x day/time profile x bounded variation",
    }
