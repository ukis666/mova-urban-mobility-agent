"""Phase 2: city graph structure, validation, reachability and route geometry."""

from collections import Counter, deque
import math

import pytest

from sim_support import SNAP, calc, compare

from mova.domain.city import HOME_LOCATION_ID, get_city, load_city, map_payload, transit_path
from mova.domain.routing import calculate_options


@pytest.fixture(scope="module")
def city():
    return get_city()


def _reachable(city, start):
    seen, q = {start}, deque([start])
    while q:
        cur = q.popleft()
        for nb, _ in city.adjacency[cur]:
            if nb not in seen:
                seen.add(nb)
                q.append(nb)
    return seen


def test_size_and_structure_targets(city):
    assert 100 <= len(city.nodes) <= 150
    pois = [l for l in city.locations.values() if l.kind != "home"]
    assert len(pois) >= 20
    assert len({n.district for n in city.nodes.values()}) >= 8
    classes = Counter(r.road_class for r in city.roads.values())
    assert {"avenue", "street", "side", "connector"} <= set(classes)
    assert len({r.name for r in city.roads.values()}) >= 25
    assert sum(1 for l in city.lines.values() if l.mode == "bus") >= 3
    assert sum(1 for l in city.lines.values() if l.mode == "metro") >= 1


def test_not_a_grid(city):
    # irregular geometry: many distinct edge bearings, not just horizontal/vertical
    bearings = set()
    for r in city.roads.values():
        a, b = city.nodes[r.a], city.nodes[r.b]
        bearings.add(round(math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 180 / 5))
    assert len(bearings) >= 15
    degrees = Counter(len(v) for v in city.adjacency.values())
    assert degrees[3] >= 20 and degrees[4] >= 3          # real T- and X-intersections


def test_graph_connected_and_all_locations_reachable(city):
    home = city.locations[HOME_LOCATION_ID].node
    reach = _reachable(city, home)
    assert reach == set(city.nodes)
    assert all(loc.node in reach for loc in city.locations.values())


def test_visual_crossings_are_graph_intersections(city):
    assert city.crossings_without_node() == []


def test_river_crossed_only_by_bridges(city):
    river = city.raw["map"]["river"]["points"]

    def side(node):  # sign of the node's position relative to the river centre line
        for (x1, y1), (x2, y2) in zip(river, river[1:]):
            if x1 <= node.x <= x2:
                ry = y1 + (y2 - y1) * (node.x - x1) / (x2 - x1)
                return (node.y > ry + 1) - (node.y < ry - 1)
        return 0

    crossing_roads = set()
    for r in city.roads.values():
        sa, sb = side(city.nodes[r.a]), side(city.nodes[r.b])
        if sa * sb < 0 or (sa == 0) != (sb == 0):     # opposite banks, or one end on the river
            assert r.bridge, r.name
            crossing_roads.add(r.name)
    assert len(crossing_roads) >= 4


def test_bus_lines_follow_existing_roads(city):
    for line in city.lines.values():
        path = transit_path(line)
        if line.mode == "bus":
            assert all(city.road_between(a, b) for a, b in zip(path, path[1:])), line.id
        assert path[0] == line.stops[0] and path[-1] == line.stops[-1]


def test_every_poi_pair_from_home_has_a_route(city):
    for loc_id in city.locations:
        if loc_id == HOME_LOCATION_ID or city.locations[loc_id].node == city.locations[HOME_LOCATION_ID].node:
            continue
        r = calc(city, HOME_LOCATION_ID, loc_id)
        assert r["ok"] and r["options"], loc_id


def test_route_geometry_follows_roads_and_tracks(city):
    r = calc(city, "loc_home", "loc_university")
    for opt in r["options"]:
        for leg in opt["legs"]:
            path = leg["path"]
            assert path[0] == leg["from"] and path[-1] == leg["to"]
            if leg["mode"] in ("walk", "car", "bus"):
                assert all(city.road_between(a, b) for a, b in zip(path, path[1:])), (opt["label"], leg["mode"])
            if leg["mode"] == "metro":
                stations = city.lines[leg["line"]].stops
                assert all(p in stations for p in path)
        # consecutive legs connect
        for a, b in zip(opt["legs"], opt["legs"][1:]):
            assert a["to"] == b["from"]


def test_leg_distances_match_road_lengths(city):
    r = calc(city, "loc_home", "loc_hospital")
    for opt in r["options"]:
        for leg in opt["legs"]:
            if leg["mode"] in ("walk", "car", "bus"):
                total = sum(city.road_between(a, b).length_m for a, b in zip(leg["path"], leg["path"][1:]))
                assert abs(total - leg["distance_m"]) <= 1


def test_home_location_is_configurable():
    alt = load_city(home_location_id="loc_hillcrest_residences")
    assert alt.locations[HOME_LOCATION_ID].node == alt.locations["loc_hillcrest_residences"].node
    assert alt.locations[HOME_LOCATION_ID].name == "Home (Hillcrest Residences)"
    with pytest.raises(ValueError):
        load_city(home_location_id="loc_does_not_exist")


def test_map_payload_contains_layers(city):
    m = map_payload(city)
    assert m["map"]["river"]["points"] and m["map"]["areas"] and m["map"]["districts"]
    assert m["bbox"]["max_x"] > m["bbox"]["min_x"]
    ids = {n["id"] for n in m["nodes"]}
    assert all(set(ln["path"]) <= ids for ln in m["transit_lines"])
