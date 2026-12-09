"""Deterministic domain engine tests (no LLM, no MCP)."""

import pytest

from sim_support import SNAP, calc, compare

from mova.domain.city import get_city
from mova.domain.locations import resolve
from mova.domain.routing import RoutingError, calculate_options, compare_options
from mova.domain.traffic import traffic_conditions


@pytest.fixture(scope="module")
def city():
    return get_city()


def test_city_is_valid_and_connected(city):
    assert city.validate() == []
    assert 100 <= len(city.nodes) <= 150


def test_home_to_university_offers_distinct_alternatives(city):
    r = calc(city, "loc_home", "loc_university")
    assert r["ok"] is True
    modes = {tuple(o["modes"]) for o in r["options"]}
    assert ("walk",) in modes and ("car",) in modes
    assert any("metro" in o["modes"] for o in r["options"])
    assert any("bus" in o["modes"] for o in r["options"])
    ids = [o["route_id"] for o in r["options"]]
    assert len(ids) == len(set(ids))
    s = r["summary"]
    fastest = next(o for o in r["options"] if o["route_id"] == s["fastest_route_id"])
    cheapest = next(o for o in r["options"] if o["route_id"] == s["cheapest_route_id"])
    assert fastest["total_time_min"] == min(o["total_time_min"] for o in r["options"])
    assert cheapest["fare_credits"] == min(o["fare_credits"] for o in r["options"])


def test_routing_is_deterministic(city):
    assert calc(city, "loc_home", "loc_university") == calc(city, "loc_home", "loc_university")


def test_bus_is_cheaper_but_traffic_exposed_metro_is_not(city):
    r = calc(city, "loc_home", "loc_university")
    by_id = {o["route_id"].split(":")[-1]: o for o in r["options"]}
    bus, metro = by_id["bus"], by_id["metro"]
    assert bus["fare_credits"] < metro["fare_credits"]
    assert bus["traffic_delay_min"] > 0
    assert metro["traffic_delay_min"] == 0 and metro["traffic_exposure"] == "none"


def test_budget_constraint_is_verified(city):
    r = calc(city, "loc_home", "loc_university", max_fare_credits=3)
    for o in r["options"]:
        assert o["constraints"]["max_fare_credits"]["satisfied"] == (o["fare_credits"] <= 3)
    assert r["summary"]["cheapest_valid_route_id"] in r["summary"]["route_ids_satisfying_all_constraints"]


def test_deadline_and_avoid_modes(city):
    r = calc(city, "loc_home", "loc_university", arrive_by="08:30", avoid_modes=["car"])
    assert all("car" not in o["modes"] for o in r["options"])
    for o in r["options"]:
        assert "arrive_by" in o["constraints"]


@pytest.mark.parametrize("kwargs,code", [
    ({"max_fare_credits": -5}, "invalid_constraint"),
    ({"max_walking_m": -1}, "invalid_constraint"),
    ({"arrive_by": "25:00"}, "invalid_constraint"),
    ({"arrive_by": "07:00"}, "invalid_constraint"),
    ({"avoid_modes": ["teleport"]}, "invalid_constraint"),
])
def test_invalid_constraints_raise(city, kwargs, code):
    with pytest.raises(RoutingError) as exc:
        calc(city, "loc_home", "loc_hospital", **kwargs)
    assert exc.value.code == code


def test_unknown_and_same_location(city):
    with pytest.raises(RoutingError) as exc:
        calc(city, "home", "loc_university")
    assert exc.value.code == "unknown_location_id"
    with pytest.raises(RoutingError) as exc:
        calc(city, "loc_home", "loc_home")
    assert exc.value.code == "same_location"


def test_compare_options(city):
    r = calc(city, "loc_home", "loc_university")
    s = r["summary"]
    c = compare(city, [s["fastest_route_id"], s["cheapest_route_id"]])
    assert c["best_by"]["time"] == s["fastest_route_id"]
    assert c["best_by"]["fare"] == s["cheapest_route_id"]
    with pytest.raises(RoutingError):
        compare(city, ["rt:loc_home:loc_university:teleport", s["fastest_route_id"]])


@pytest.mark.parametrize("query,status,expected", [
    ("my home", "resolved", "loc_home"),
    ("the university", "resolved", "loc_university"),
    ("üniversite", "resolved", "loc_university"),
    ("hastane", "resolved", "loc_hospital"),
    ("the station", "ambiguous", None),
    ("Moon Base", "not_found", None),
])
def test_location_resolution(city, query, status, expected):
    r = resolve(city, query)
    assert r["status"] == status
    if expected:
        assert r["location"]["location_id"] == expected


def test_typo_gets_suggestion(city):
    r = resolve(city, "univeristy")
    assert r["status"] == "not_found"
    assert r["suggestions"][0]["location_id"] == "loc_university"


def test_traffic_conditions(city):
    t = traffic_conditions(city, SNAP)  # Test Mode: Monday 08:15, weekday morning peak
    assert t["roads"][0]["road"] == "ASD Avenue" and t["roads"][0]["traffic_level"] == "heavy"
    assert t["scenario"]["revision"] == SNAP.revision
    assert traffic_conditions(city, SNAP, "Atlantis Road")["ok"] is False
