"""Phase 4: transport economics, service schedules, reliability and numerical consistency."""

import itertools
import math

import pytest

from mova.domain.city import get_city
from mova.domain.economics import car_costs, headway_at
from mova.domain.routing import RoutingError, calculate_options, evaluate_car_path
from mova.domain.traffic_model import hhmm_to_min
from sim_support import SNAP

CITY = get_city()
PAIRS = [("loc_home", "loc_university"), ("loc_home", "loc_hospital"), ("loc_home", "loc_harbor_mall"),
         ("loc_hillcrest_residences", "loc_central_square"), ("loc_tech_park", "loc_stadium"),
         ("loc_harbor_pier", "loc_city_library"), ("loc_university", "loc_campus_gate")]
UNI = CITY.locations["loc_university"].node


def calc(o="loc_home", d="loc_university", **kw):
    return calculate_options(CITY, o, d, world=SNAP, **kw)


def by_profile(result):
    return {opt["route_id"].split(":")[-1]: opt for opt in result["options"]}


# ---- car cost model -------------------------------------------------------------------------

def test_car_cost_components_and_total():
    c = car_costs(CITY, 4000, 3.0, UNI)
    b = c["cost_breakdown"]
    assert set(b) == {"base_fuel_credits", "congestion_fuel_credits", "operating_cost_credits", "parking_credits"}
    assert c["total_credits"] == round(sum(b.values()), 2)
    assert b["base_fuel_credits"] == round(4 * 7.0 / 100 * 3.0, 2)        # 4 km x 7 l/100 km x 3 cr/l
    assert b["congestion_fuel_credits"] == round(3.0 * 0.03 * 3.0, 2)     # 3 min x 0.03 l/min x 3 cr/l
    assert b["operating_cost_credits"] == round(4 * 0.55, 2)
    assert b["parking_credits"] == 5.0 and c["parking_access_min"] == 6.0  # university parking


def test_car_cost_monotonic_in_traffic_and_distance():
    prev = None
    for delay in (0, 1, 2.5, 5, 10, 20):
        c = car_costs(CITY, 5000, delay, UNI)
        if prev:
            assert c["total_credits"] >= prev["total_credits"] and c["fuel_l"] >= prev["fuel_l"]
        prev = c
    assert car_costs(CITY, 8000, 2, UNI)["total_credits"] > car_costs(CITY, 4000, 2, UNI)["total_credits"]


def test_heavier_traffic_raises_car_time_fuel_and_cost_on_the_same_route():
    path = by_profile(calc())["car"]["legs"][0]["path"]
    peak = evaluate_car_path(CITY, SNAP, path)
    calm = evaluate_car_path(CITY, SNAP.at(minute=hhmm_to_min("13:00")), path)
    night = evaluate_car_path(CITY, SNAP.at(minute=hhmm_to_min("03:00")), path)
    assert peak["distance_m"] == calm["distance_m"] == night["distance_m"]
    assert peak["traffic_delay_min"] > calm["traffic_delay_min"] >= night["traffic_delay_min"]
    assert peak["driving_min"] > calm["driving_min"] >= night["driving_min"]
    assert peak["fuel_l"] > calm["fuel_l"] >= night["fuel_l"]
    assert peak["cost_credits"] > calm["cost_credits"] >= night["cost_credits"]
    # the engine's own result for this route matches the re-evaluation
    leg = by_profile(calc())["car"]["legs"][0]
    assert (leg["driving_min"], leg["fuel_l"], leg["fare_credits"]) == (peak["driving_min"], peak["fuel_l"], peak["cost_credits"])


def test_car_time_includes_access_and_parking():
    leg = by_profile(calc())["car"]["legs"][0]
    assert leg["time_min"] == round(leg["driving_min"] + leg["origin_access_min"] + leg["parking_access_min"], 1)


def test_car_is_normally_the_most_expensive():
    dearer = total = 0
    for o, d in itertools.permutations(["loc_home", "loc_university", "loc_hospital", "loc_harbor_mall",
                                        "loc_central_square", "loc_tech_park", "loc_stadium"], 2):
        opts = calc(o, d)["options"]
        car = [x for x in opts if x["modes"] == ["car"]]
        transit = [x for x in opts if set(x["modes"]) & {"bus", "metro"}]
        if car and transit:
            total += 1
            dearer += car[0]["fare_credits"] > min(x["fare_credits"] for x in transit)
    assert total >= 30 and dearer / total >= 0.9


# ---- transit fares, schedules, transfers ----------------------------------------------------

def test_transfer_discount_explicit_and_fares_sum():
    bm = by_profile(calc())["bus_metro"]
    transit = [lg for lg in bm["legs"] if lg["mode"] in ("bus", "metro")]
    assert len(transit) == 2 and bm["transfers"] == 1
    second = transit[1]
    assert second["cost_breakdown"]["transfer_discount_credits"] == -round(second["cost_breakdown"]["fare_credits"] * 0.5, 2)
    assert "transfer_discount_credits" not in transit[0]["cost_breakdown"]
    assert bm["fare_credits"] == round(sum(lg["fare_credits"] for lg in bm["legs"]), 2)


def test_headway_by_period_and_service_hours():
    b1 = CITY.lines["B1"].headway_min
    assert headway_at(CITY, b1, 0, hhmm_to_min("08:15")) == b1 * 0.8     # weekday peak
    assert headway_at(CITY, b1, 0, hhmm_to_min("13:00")) == b1           # regular
    assert headway_at(CITY, b1, 0, hhmm_to_min("23:30")) == b1 * 2.0     # late evening
    assert headway_at(CITY, b1, 5, hhmm_to_min("13:00")) == b1 * 1.25    # weekend daytime
    assert headway_at(CITY, b1, 0, hhmm_to_min("03:00")) is None         # no service at night
    bus_leg = by_profile(calc())["bus"]["legs"][0]
    assert bus_leg["wait_min"] == round(bus_leg["headway_min"] / 2, 1)


def test_late_night_has_no_transit_options():
    r = calc(departure_time="03:00")
    assert {tuple(o["modes"]) for o in r["options"]} == {("car",), ("walk",)}
    no_car = calc(departure_time="03:00", avoid_modes=["car"])
    assert [o["modes"] for o in no_car["options"]] == [["walk"]]


def test_walking_is_free_and_uncongested():
    for o, d in PAIRS:
        w = by_profile(calc(o, d)).get("walk")
        assert w["fare_credits"] == 0 and w["traffic_delay_min"] == 0 and w["cost_breakdown"] == {}
        assert w["total_time_min"] == round(w["walking_distance_m"] / 80, 1) or \
            math.isclose(w["total_time_min"], w["walking_distance_m"] / 80, abs_tol=0.1)


# ---- consistency of every option ------------------------------------------------------------

@pytest.mark.parametrize("o,d", PAIRS)
def test_totals_breakdowns_arrival_and_transfers_consistent(o, d):
    r = calc(o, d)
    depart = hhmm_to_min(SNAP.time)
    for opt in r["options"]:
        legs = opt["legs"]
        assert opt["fare_credits"] == round(sum(lg["fare_credits"] for lg in legs), 2)
        assert round(sum(opt["cost_breakdown"].values()), 2) == opt["fare_credits"]
        for lg in legs:
            if lg.get("cost_breakdown"):
                assert round(sum(lg["cost_breakdown"].values()), 2) == lg["fare_credits"]
        assert math.isclose(opt["total_time_min"], sum(lg["time_min"] for lg in legs), abs_tol=0.15)
        arrival = (depart + math.ceil(sum(lg["time_min"] for lg in legs) - 1e-9)) % 1440
        assert opt["arrival_time"] == f"{arrival // 60:02d}:{arrival % 60:02d}"
        assert opt["transfers"] == max(0, sum(lg["mode"] in ("bus", "metro") for lg in legs) - 1)
        assert opt["walking_distance_m"] == round(sum(lg["distance_m"] for lg in legs if lg["mode"] == "walk"))
        assert opt["delay_risk_min"] == round(sum(lg["delay_risk_min"] for lg in legs), 1)
        for a, b in zip(legs, legs[1:]):
            assert a["to"] == b["from"]                                    # connected legs


def test_summary_categories_are_correct():
    r = calc()
    opts, s = r["options"], r["summary"]
    ids = lambda key: min(opts, key=key)["route_id"]
    assert s["fastest_route_id"] == ids(lambda o: (o["total_time_min"], o["fare_credits"]))
    assert s["cheapest_route_id"] == ids(lambda o: (o["fare_credits"], o["total_time_min"]))
    assert s["most_reliable_route_id"] == ids(lambda o: (o["delay_risk_min"], o["total_time_min"]))
    assert s["least_walking_route_id"] == ids(lambda o: (o["walking_distance_m"], o["total_time_min"]))
    motor = [o for o in opts if o["modes"] != ["walk"]]
    assert s["cheapest_motorised_route_id"] == min(motor, key=lambda o: (o["fare_credits"], o["total_time_min"]))["route_id"]


def test_bus_cheap_but_traffic_sensitive_metro_dearer_and_predictable():
    p = by_profile(calc())  # configured example: home -> university, weekday morning peak
    bus, metro = p["bus"], p["metro"]
    assert bus["fare_credits"] < metro["fare_credits"]
    assert bus["traffic_delay_min"] > 0 and metro["traffic_delay_min"] == 0
    assert bus["delay_risk_min"] > metro["delay_risk_min"] and metro["reliability"] == "high"


def test_walk_bus_metro_journey_exists():
    labels = [o for o in calc("loc_home", "loc_riverside_park")["options"] if {"walk", "bus", "metro"} <= set(o["modes"])]
    assert labels


# ---- constraints, preferences, feasibility --------------------------------------------------

def test_constraint_checks_match_values():
    r = calc(max_fare_credits=4.0, max_walking_m=500, max_transfers=0, arrive_by="08:40")
    for o in r["options"]:
        c = o["constraints"]
        assert c["max_fare_credits"]["satisfied"] == (o["fare_credits"] <= 4.0)
        assert c["max_walking_m"]["satisfied"] == (o["walking_distance_m"] <= 500)
        assert c["max_transfers"]["satisfied"] == (o["transfers"] <= 0)
        assert c["arrive_by"]["satisfied"] == (o["arrival_time"] <= "08:40")
        assert o["satisfies_all_constraints"] == all(x["satisfied"] for x in c.values())


def test_no_feasible_option_reported():
    r = calc(max_fare_credits=1.0, max_walking_m=300)
    assert r["summary"]["feasible_option_count"] == 0 and r["summary"]["fastest_valid_route_id"] is None
    assert any(n.startswith("No option satisfies") for n in r["notes"])


def test_preference_best_match_and_validation():
    r = calc(preference="most_reliable")
    assert r["summary"]["best_match_route_id"] == r["summary"]["most_reliable_valid_route_id"]
    with pytest.raises(RoutingError):
        calc(preference="luxury")


def test_recommendation_changes_for_legitimate_reasons():
    peak, midday = calc()["summary"], calc(departure_time="13:00")["summary"]
    assert peak["fastest_route_id"].endswith(("bus_metro", "metro"))        # rush hour: rail beats the car
    assert midday["fastest_route_id"].endswith(":car")                       # light traffic: car fastest...
    mid = by_profile(calc(departure_time="13:00"))
    assert mid["car"]["fare_credits"] == max(o["fare_credits"] for o in mid.values())  # ...but dearest
    assert calc(max_fare_credits=2.5)["summary"]["cheapest_motorised_valid_route_id"].endswith(":bus")  # tight budget
    assert calc("loc_university", "loc_campus_gate")["summary"]["fastest_route_id"].endswith(":walk")  # short trip
    night = calc(departure_time="03:00")["summary"]                          # night: no transit
    assert night["fastest_route_id"].endswith(":car")
