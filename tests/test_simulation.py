"""Phase 3: simulation clock, scenarios and seeded time-dependent traffic."""

import json

import pytest

from mova.domain.city import get_city
from mova.domain.routing import calculate_options, compare_options
from mova.domain.traffic_model import MIN_PER_DAY, TrafficModel, hhmm_to_min
from mova.domain.world import World, WorldError
from sim_support import make_world

CITY = get_city()
CFG = CITY.raw["traffic_model"]
ROADS = sorted({(r.name, r.road_class) for r in CITY.roads.values()})
MON, SAT, SUN = 0, 5, 6


class FakeClock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def by_profile(result):
    return {o["route_id"].split(":")[-1]: o for o in result["options"]}


# ---- traffic model -------------------------------------------------------------------------

def test_same_seed_same_traffic():
    a, b = TrafficModel(CFG, 777), TrafficModel(CFG, 777)
    for name, cls in ROADS:
        for m in (0, 450, 515, 1050, 1300):
            assert a.factor(name, cls, MON, m) == b.factor(name, cls, MON, m)


def test_different_seeds_vary_but_stay_plausible():
    a, b = TrafficModel(CFG, 1), TrafficModel(CFG, 2)
    diffs = sum(a.factor(n, c, MON, 515) != b.factor(n, c, MON, 515) for n, c in ROADS)
    assert diffs >= len(ROADS) // 2
    for seed in range(20):
        m = TrafficModel(CFG, seed)
        for n, c in ROADS:
            for day in (MON, SAT):
                for minute in range(0, MIN_PER_DAY, 45):
                    assert 1.0 <= m.factor(n, c, day, minute) <= 2.6


@pytest.mark.parametrize("seed", range(25))
def test_asd_avenue_weekday_morning_band(seed):
    m = TrafficModel(CFG, seed)
    base = m.baseline("ASD Avenue", "avenue")
    for t in ("08:00", "08:37", "09:15", "09:59"):
        inc = m.factor("ASD Avenue", "avenue", MON, hhmm_to_min(t)) / base - 1
        assert 0.40 - 0.006 <= inc <= 0.60 + 0.006, (seed, t, inc)


def test_weekday_vs_weekend_and_peaks():
    m = TrafficModel(CFG, 452)
    asd = lambda d, t: m.factor("ASD Avenue", "avenue", d, hhmm_to_min(t))
    harbor = lambda d, t: m.factor("Harbor Boulevard", "avenue", d, hhmm_to_min(t))
    assert asd(MON, "08:30") > asd(SAT, "08:30") * 1.25          # no weekday morning peak at weekends
    assert harbor(MON, "17:30") > harbor(MON, "11:00") * 1.2     # evening peak
    assert harbor(SAT, "15:00") > harbor(MON, "15:00") * 1.15    # weekend shopping traffic
    assert asd(MON, "03:00") < asd(MON, "12:00")                 # night reduction
    stadium = lambda d: m.factor("Stadium Road", "street", d, hhmm_to_min("15:00"))
    assert stadium(SAT) > stadium(SUN) * 1.3                     # Saturday match day


def test_explain_reports_active_profiles():
    info = TrafficModel(CFG, 452).explain("ASD Avenue", "avenue", MON, hhmm_to_min("08:30"))
    assert info["active_profiles"][0]["profile"] == "weekday morning peak"
    assert 40 <= info["change_vs_baseline_percent"] <= 60


# ---- world: clock, scenarios, revisions ----------------------------------------------------

def test_clock_play_pause_speed_and_rollover():
    clk = FakeClock()
    w = make_world(clock=clk)
    assert w.status()["time"] == "08:15" and not w.status()["running"]
    w.play(60)                      # 60 simulated seconds per real second
    clk.t += 30
    assert w.status()["time"] == "08:45"
    w.pause()
    clk.t += 600
    assert w.status()["time"] == "08:45"
    w.set_time("Sunday", "23:50")
    w.advance(20)
    st = w.status()
    assert (st["day"], st["time"]) == ("Monday", "00:10")
    w.set_speed(900)
    w.play()
    clk.t += 4                      # 4 s x 15 min/s = 60 min
    assert w.status()["time"] == "01:10"


def test_invalid_clock_actions():
    w = make_world()
    for call in (lambda: w.set_speed(7), lambda: w.advance(0), lambda: w.set_time("Funday"),
                 lambda: w.set_time(None, "25:99"), lambda: w.new_scenario("chaos")):
        with pytest.raises(WorldError):
            call()


def test_revision_is_stable_and_identifies_state():
    clk = FakeClock()
    w = make_world(clock=clk)
    r1 = w.snapshot().revision
    clk.t += 1000
    assert w.snapshot().revision == r1 == "TEST-20261209/Mon-0815"   # paused: reading never changes it
    w.advance(15)
    assert w.snapshot().revision == "TEST-20261209/Mon-0830"
    assert make_world().snapshot().at(minute=hhmm_to_min("08:30")).revision == "TEST-20261209/Mon-0830"


def test_new_scenario_modes():
    w = make_world(mode="random")
    seeds = {w.status()["seed"]}
    for _ in range(3):
        seeds.add(w.new_scenario()["seed"])
    assert len(seeds) == 4                                       # random mode: new seed each time
    demo = w.new_scenario("demo")
    assert (demo["seed"], demo["scenario_id"], demo["time"], demo["running"]) == (452, "DEMO-452", "08:15", False)
    assert w.new_scenario("demo")["seed"] == 452                 # demo stays fixed
    assert w.new_scenario("test")["scenario_id"] == "TEST-20261209"
    assert w.new_scenario("random", seed=4242)["scenario_id"] == "SC-4242"


def test_state_persists_and_resumes(tmp_path):
    f = tmp_path / "state.json"
    raw = CITY.raw
    w = World(raw["traffic_model"], raw["simulation"]["presets"], mode="random", seed=31337, state_file=f)
    w.set_time("Friday", "17:40")
    again = World(raw["traffic_model"], raw["simulation"]["presets"], mode="random", state_file=f, resume=True)
    assert again.snapshot().revision == "SC-31337/Fri-1740"
    assert json.loads(f.read_text())["seed"] == 31337


# ---- time-dependent routing ----------------------------------------------------------------

def test_travel_times_respond_to_traffic_metro_and_walk_do_not():
    snap = make_world().snapshot()
    peak = by_profile(calculate_options(CITY, "loc_home", "loc_university", world=snap))
    calm = by_profile(calculate_options(CITY, "loc_home", "loc_university", world=snap, departure_time="13:00"))
    assert peak["car"]["total_time_min"] > calm["car"]["total_time_min"]
    assert peak["car"]["traffic_delay_min"] > calm["car"]["traffic_delay_min"]
    assert peak["bus"]["traffic_delay_min"] > calm["bus"]["traffic_delay_min"]
    ride = lambda o: [round(lg["time_min"] - lg["wait_min"], 1) for lg in o["legs"] if lg["mode"] == "metro"]
    assert ride(peak["metro"]) == ride(calm["metro"])        # rail ride time ignores road traffic
    assert peak["metro"]["traffic_delay_min"] == 0
    assert peak["walk"]["total_time_min"] == calm["walk"]["total_time_min"]


def test_metro_independent_of_road_congestion_same_time_other_seed():
    presets = CITY.raw["simulation"]["presets"]
    a = World(CFG, presets, mode="random", seed=5).snapshot()
    b = World(CFG, presets, mode="random", seed=6).snapshot()
    ra = by_profile(calculate_options(CITY, "loc_home", "loc_university", world=a))
    rb = by_profile(calculate_options(CITY, "loc_home", "loc_university", world=b))
    assert ra["metro"]["total_time_min"] == rb["metro"]["total_time_min"]
    assert ra["car"]["total_time_min"] != rb["car"]["total_time_min"]


def test_route_results_carry_scenario_revision_and_what_if():
    snap = make_world().snapshot()
    now = calculate_options(CITY, "loc_home", "loc_hospital", world=snap)
    assert now["scenario"]["revision"] == snap.revision and now["scenario"]["what_if"] is False
    later = calculate_options(CITY, "loc_home", "loc_hospital", world=snap, departure_time="18:00", departure_day="Friday")
    assert later["scenario"]["revision"] == "TEST-20261209/Fri-1800" and later["scenario"]["what_if"] is True
    assert later["simulation_time"] == "Friday 18:00"


def test_same_scenario_same_routes_different_seed_differs():
    a = World(CFG, CITY.raw["simulation"]["presets"], mode="random", seed=11).snapshot()
    b = World(CFG, CITY.raw["simulation"]["presets"], mode="random", seed=11).snapshot()
    c = World(CFG, CITY.raw["simulation"]["presets"], mode="random", seed=99).snapshot()
    ra = calculate_options(CITY, "loc_home", "loc_university", world=a)
    rb = calculate_options(CITY, "loc_home", "loc_university", world=b)
    rc = calculate_options(CITY, "loc_home", "loc_university", world=c)
    strip = lambda r: [(o["route_id"], o["total_time_min"]) for o in r["options"]]
    assert strip(ra) == strip(rb)
    assert strip(ra) != strip(rc)


def test_compare_uses_cached_values_and_flags_mixed_revisions():
    snap = make_world().snapshot()
    r1 = calculate_options(CITY, "loc_home", "loc_university", world=snap)
    r2 = calculate_options(CITY, "loc_home", "loc_university", world=snap.at(minute=780))
    car1 = by_profile(r1)["car"]
    cache = {car1["route_id"]: (car1, r1["scenario"]),
             by_profile(r2)["metro"]["route_id"]: (by_profile(r2)["metro"], r2["scenario"])}
    c = compare_options(CITY, [car1["route_id"], by_profile(r2)["metro"]["route_id"]], world=snap.at(minute=780), cache=cache)
    assert c["compared"][0]["total_time_min"] == car1["total_time_min"]   # exact value the user saw
    assert len(c["revisions"]) == 2 and "warning" in c
