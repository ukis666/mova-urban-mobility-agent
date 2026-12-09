"""Phase 5: disruptions, route re-validation (replanning trigger), constraint memory, fallback."""

import pytest

from mova.agent.answer_check import unsupported_values
from mova.agent.fallback import is_turkish, render_route_summary
from mova.agent.grounding import conversation_constraints
from mova.domain.city import get_city
from mova.domain.routing import RoutingError, calculate_options, check_route, evaluate_car_path
from mova.domain.world import WorldError
from mova.web.app import task_state_from, task_state_note
from sim_support import make_world

CITY = get_city()
ROADS = {r.name for r in CITY.roads.values()}
LINES = set(CITY.lines)


def world_with(*disruptions):
    w = make_world()
    for kind, target, *f in disruptions:
        w.add_disruption(kind, target, f[0] if f else None, valid_roads=ROADS, valid_lines=LINES)
    return w


def options(snap, o="loc_home", d="loc_university", **kw):
    r = calculate_options(CITY, o, d, world=snap, **kw)
    return r, {opt["route_id"].split(":")[-1]: opt for opt in r["options"]}


def test_disruptions_change_revision_deterministically_and_clear():
    base = make_world().snapshot().revision
    a, b = world_with(("road_closure", "Old Bridge Road")), world_with(("road_closure", "Old Bridge Road"))
    assert a.snapshot().revision == b.snapshot().revision != base
    assert a.snapshot().describe()["disruptions"][0]["description"] == "Old Bridge Road closed to cars and buses"
    a.clear_disruptions()
    assert a.snapshot().revision == base


@pytest.mark.parametrize("kind,target,factor", [("teleport", "Maple Avenue", None), ("road_closure", "Nowhere Road", None),
                                                ("line_suspension", "B99", None), ("incident", "Maple Avenue", 9.0)])
def test_invalid_disruptions_rejected(kind, target, factor):
    with pytest.raises(WorldError):
        make_world().add_disruption(kind, target, factor, valid_roads=ROADS, valid_lines=LINES)


def test_road_closure_reroutes_car_and_removes_bus_through_it():
    _, before = options(make_world().snapshot())
    snap = world_with(("road_closure", "Old Bridge Road")).snapshot()
    _, after = options(snap)
    assert "Old Bridge Road" in before["car"]["legs"][0]["roads"]
    assert "Old Bridge Road" not in after["car"]["legs"][0]["roads"]          # detour
    assert after["car"]["total_time_min"] >= before["car"]["total_time_min"]
    for opt in after.values():                                                # nothing drives over it
        for leg in opt["legs"]:
            if leg["mode"] in ("car", "bus"):
                assert "Old Bridge Road" not in leg["roads"]


def test_line_suspension_removes_line_and_metro_unaffected_by_road_closure():
    _, after = options(world_with(("line_suspension", "M1")).snapshot())
    assert all(leg.get("line") != "M1" for o in after.values() for leg in o["legs"])
    _, closed = options(world_with(("road_closure", "River Avenue")).snapshot())
    _, base = options(make_world().snapshot())
    assert closed["metro"]["total_time_min"] == base["metro"]["total_time_min"]


def test_incident_slows_road_users_only():
    _, base = options(make_world().snapshot())
    _, inc = options(world_with(("incident", "Old Bridge Road", 2.5)).snapshot())
    assert inc["car"]["total_time_min"] >= base["car"]["total_time_min"]
    assert inc["metro"]["total_time_min"] == base["metro"]["total_time_min"]
    assert inc["walk"]["total_time_min"] == base["walk"]["total_time_min"]


def _check(route_profile, snap_after, **kw):
    r, before = options(make_world().snapshot(), **kw)
    opt = before[route_profile]
    args = {k: v for k, v in kw.items()}
    return check_route(CITY, opt["route_id"], opt, r["scenario"], args, world=snap_after)


def test_check_route_ok_when_nothing_changed():
    out = _check("bus", make_world().snapshot())
    assert out["status"] == "ok" and out["still_valid"] and out["reasons"] == []
    assert out["current"]["total_time_min"] == out["previous"]["total_time_min"]


def test_check_route_blocked_by_closure_and_suspension():
    out = _check("bus", world_with(("road_closure", "ASD Avenue")).snapshot())
    assert out["status"] == "blocked" and not out["still_valid"]
    assert any("ASD Avenue is closed" in r for r in out["reasons"])
    assert out["active_disruptions"] and "calculate_route_options" in out["advice"]
    out = _check("bus_metro", world_with(("line_suspension", "M1")).snapshot())
    assert out["status"] == "blocked" and any("M1" in r for r in out["reasons"])
    assert out["current_best_route_ids"]["fastest_route_id"] != "rt:loc_home:loc_university:bus_metro"


def test_check_route_delayed_by_incident_and_constraint_violation():
    out = _check("bus", world_with(("incident", "ASD Avenue", 4.0)).snapshot())
    assert out["status"] == "delayed"
    assert out["current"]["total_time_min"] > out["previous"]["total_time_min"]
    r, before = options(make_world().snapshot())
    deadline = before["bus"]["arrival_time"]
    out = _check("bus", world_with(("incident", "ASD Avenue", 4.0)).snapshot(), arrive_by=deadline)
    assert out["status"] == "delayed" and any("constraint" in x or "rose" in x for x in out["reasons"])


def test_evaluate_car_path_reports_closed_roads():
    _, before = options(make_world().snapshot())
    path = before["car"]["legs"][0]["path"] if "path" in before["car"]["legs"][0] else None
    if path is None:
        pytest.skip("car leg does not expose its node path")
    out = evaluate_car_path(CITY, world_with(("road_closure", "Old Bridge Road")).snapshot(), path)
    assert out["closed_roads_on_path"] == ["Old Bridge Road"]


def test_conversation_constraints_persist_override_and_clear():
    turns = ["I only have 4 credits. Home to the university?", "What about the hospital?"]
    assert conversation_constraints(turns) == {"max_fare_credits": 4.0}
    assert conversation_constraints(turns + ["Actually I have 6 credits now."])["max_fare_credits"] == 6.0
    assert "max_fare_credits" not in conversation_constraints(turns + ["Forget the budget, fastest way?"])
    dl = ["I must arrive by 09:00. Home to the university?", "And to the hospital?"]
    assert "arrive_by" not in conversation_constraints(dl)                 # deadlines are trip-specific
    assert conversation_constraints(["4 kredim var, evden üniversiteye?", "Peki hastaneye?"]) == {"max_fare_credits": 4.0}


def test_probability_claims_are_always_flagged():
    assert unsupported_values("There is a 90% chance you arrive on time.", ["{}"])
    assert unsupported_values("Zamanında varma ihtimali yüzde 85 ihtimal.", ["{}"])
    assert not unsupported_values("The bus takes 26.4 min.", ['{"total_time_min": 26.4}'])


def test_fallback_summary_uses_engine_values_only():
    r = calculate_options(CITY, "loc_home", "loc_university", world=make_world().snapshot(), max_fare_credits=2.5)
    for lang_text in ("Home to university with 2.5 credits?", "2.5 kredi ile evden üniversiteye nasıl giderim?"):
        text = render_route_summary(r, lang_text)
        import json
        assert not unsupported_values(text, [json.dumps(r)]), text
        assert ("kredi" in text) == is_turkish(lang_text)


def test_task_state_note_carries_trip_and_constraints():
    r = calculate_options(CITY, "loc_home", "loc_university", world=make_world().snapshot(), max_fare_credits=4)
    ts = task_state_from(r, None)
    assert ts["constraints"] == {"max_fare_credits": 4} and ts["destination"]["location_id"] == "loc_university"
    note = task_state_note(ts)
    assert "loc_university" in note and "max_fare_credits=4" in note and ts["recommended_route_id"] in note
    assert task_state_from(None, ts) is ts


def test_claim_checks_only_option_and_unknown_place():
    from mova.agent.answer_check import unsupported_claims
    r = calculate_options(CITY, "loc_home", "loc_university", world=make_world().snapshot(), max_fare_credits=2.5)
    assert r["summary"]["feasible_option_count"] == 2
    assert unsupported_claims("Walking is the only viable option. No other route fits your budget.", r, [])
    assert not unsupported_claims("Bus 1 (2.0 credits) and walking both fit your budget.", r, [])
    one = calculate_options(CITY, "loc_home", "loc_university", world=make_world().snapshot(), max_fare_credits=1)
    assert not unsupported_claims("Walking is the only option within 1 credit.", one, [])
    assert unsupported_claims("There is no such location as the Moon Base.", None, [])
    assert not unsupported_claims("There is no such location as the Moon Base.", None, ["not_found"])
    assert unsupported_claims("Ay Üssü bulunamadı.", None, ["resolved"])


def test_category_claims_match_route_summary():
    from mova.agent.answer_check import category_claim_errors
    r = calculate_options(CITY, "loc_home", "loc_university", world=make_world().snapshot())
    s = {k: v for k, v in r["summary"].items()}
    lab = {o["route_id"]: o["label"] for o in r["options"]}
    fastest, rel = lab[s["fastest_route_id"]], lab[s["most_reliable_route_id"]]
    assert not category_claim_errors(f"{fastest} is the fastest option. {rel} is the most reliable.", r)
    wrong = next(l for l in lab.values() if l not in (fastest,) and l != lab[s["fastest_valid_route_id"]])
    assert category_claim_errors(f"{wrong} is the fastest way to get there.", r)
    car = next(o for o in r["options"] if o["modes"] == ["car"])
    assert car["route_id"] not in (s["most_reliable_route_id"], s["fastest_route_id"])
    errs = category_claim_errors("The Car option (21.4 min) is the fastest and most reliable under current conditions.", r)
    assert any("fastest" in e for e in errs) and any("most reliable" in e for e in errs)
    # 'Walk + Metro' must not be attributed to 'Walk'
    assert not category_claim_errors("Walk + Metro Line M1 costs 3.5 credits; Walk is the cheapest.", r)
