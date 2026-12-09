"""Build the MOVA city (mova/data/city.json) from a compact, hand-designed specification.

The city is fictional. Roads are authored as named polylines (metres, y grows southwards). The
builder turns them into a planar road graph:

1. every geometric crossing of two roads becomes a shared intersection node, so a visual
   intersection always is a graph intersection (no hidden overpasses);
2. a road ending close to another road is joined to it (T-junction);
3. long road sections get intermediate shape nodes so streets follow their drawn geometry;
4. points of interest are attached to the nearest road (inserting a node when needed);
5. bus lines are routed along real streets between their stops; metro lines run between stations;
6. roads may only cross the river where they are marked as bridges.

The output is deterministic (no randomness). Re-run after editing the spec:
    .venv\\Scripts\\python.exe scripts\\build_city.py
"""

from __future__ import annotations

import heapq
import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mova" / "data" / "city.json"

MERGE_M = 35.0          # control points closer than this are the same place
T_JOIN_M = 70.0         # a road end this close to another road is joined to it
DENSIFY_M = 560.0       # insert shape nodes on longer sections
POI_MAX_OFFSET_M = 260  # POIs must be this close to a road

# ---------------------------------------------------------------------------------------------
# Specification
# ---------------------------------------------------------------------------------------------

RIVER = [(0, 3050), (900, 2950), (1700, 2900), (2500, 3050), (3200, 3000), (3900, 2920),
         (4600, 3100), (5300, 3050), (6000, 2950), (7000, 3100)]

# (name, class, points, is_bridge)
ROADS = [
    # --- main avenues -----------------------------------------------------------------------
    ("Westgate Avenue", "avenue", [(200, 1750), (800, 1800), (1500, 1900), (2200, 2050), (2750, 2150), (3300, 2250)], False),
    ("ASD Avenue", "avenue", [(3300, 2250), (3900, 2150), (4500, 2200), (5200, 2350), (5800, 2480), (6300, 2550)], False),
    ("Harbor Boulevard", "avenue", [(3300, 2250), (3700, 1850), (4200, 1450), (4800, 1150), (5500, 1000), (6300, 950), (6800, 950)], False),
    ("Northern Boulevard", "avenue", [(800, 1800), (1100, 1250), (1700, 850), (2500, 600), (3300, 500), (4100, 550), (4800, 700), (5500, 1000)], False),
    ("River Avenue", "avenue", [(200, 2780), (900, 2700), (1700, 2650), (2500, 2800), (3200, 2760), (3900, 2680), (4600, 2850), (5300, 2800), (6000, 2700), (6800, 2820)], False),
    ("Maple Avenue", "avenue", [(300, 4100), (800, 3950), (1400, 3800), (1900, 3750), (2350, 3700), (3000, 3750), (4000, 3800)], False),
    ("Old Bridge Road", "avenue", [(2350, 3700), (2500, 3330), (2500, 2800), (2750, 2500), (3300, 2250)], True),
    ("Eastfield Road", "avenue", [(5300, 4300), (5300, 3700), (5300, 3330), (5300, 2800), (5200, 2350)], True),
    # --- secondary streets ------------------------------------------------------------------
    ("South Shore Road", "street", [(200, 3320), (900, 3230), (1700, 3180), (2500, 3330), (3200, 3280), (3900, 3200), (4600, 3380), (5300, 3330), (6000, 3230), (6800, 3380)], False),
    ("West Bridge Road", "street", [(800, 3950), (850, 3600), (900, 3230), (900, 2700), (850, 2250), (800, 1800)], True),
    ("Garden Road", "street", [(3900, 3200), (3900, 2680), (3900, 2150)], True),
    ("Market Street", "street", [(2200, 2050), (2450, 1700), (2700, 1400), (2950, 1000), (3300, 500)], False),
    ("Library Street", "street", [(3300, 2250), (3250, 1800), (3200, 1400), (3150, 950), (3300, 500)], False),
    ("Campus Road", "street", [(6300, 950), (6350, 1500), (6350, 2000), (6300, 2550)], False),
    ("Hospital Avenue", "street", [(4600, 3380), (5000, 3750), (5600, 3800), (6200, 3650), (6800, 3380)], False),
    ("Stadium Road", "street", [(3900, 3200), (4000, 3800), (4400, 4200), (5300, 4300)], False),
    ("Tech Way", "street", [(3150, 950), (3700, 950), (4100, 1000), (4800, 1150)], False),
    ("Pier Road", "street", [(5500, 1000), (5650, 600), (5900, 380)], False),
    ("Hillcrest Road", "street", [(1100, 1250), (1500, 1500), (1500, 1900)], False),
    # --- side streets and connectors ----------------------------------------------------------
    ("Cathedral Lane", "side", [(2450, 1700), (2850, 1750), (3250, 1800), (3700, 1850)], False),
    ("Guild Street", "side", [(2700, 1400), (3200, 1400), (3700, 1300), (4200, 1450)], False),
    ("Mill Lane", "side", [(2750, 2150), (2750, 2500)], False),
    ("Park Lane", "side", [(4500, 2200), (4600, 2850)], False),
    ("Orchard Lane", "side", [(1700, 850), (1900, 1300), (2450, 1700)], False),
    ("Hillcrest Close", "side", [(1500, 1500), (1900, 1300)], False),
    ("Maple Crescent", "side", [(800, 3950), (950, 4350), (1500, 4400), (1900, 3750)], False),
    ("Birch Street", "side", [(1400, 3800), (1400, 3190)], False),
    ("Dock Street", "side", [(4800, 700), (5650, 600)], False),
    ("Foundry Street", "side", [(4100, 1000), (4100, 550)], False),
    ("Riverside Walk", "connector", [(3200, 2760), (3200, 3280)], True),
    ("Campus Walk", "connector", [(6300, 2550), (6000, 2700)], False),
    ("Terminal Way", "connector", [(850, 2250), (1500, 2200), (1500, 1900)], False),
    ("Clinic Lane", "connector", [(5600, 3800), (5800, 3330)], False),
    ("Stadium Lane", "side", [(3000, 3750), (3200, 3280)], False),
]

DISTRICTS = [
    ("Old Town", 3000, 1850), ("Centre", 3500, 2400), ("Westgate", 700, 2150), ("Hillcrest", 1500, 1150),
    ("Northside", 3700, 800), ("Harbor", 5600, 750), ("Campus", 6450, 2250), ("Riverside", 4200, 2550),
    ("Eastfield", 5400, 3650), ("Maple", 1300, 4050), ("South Shore", 2700, 3500), ("Stadium", 4500, 3900),
]

# Areas drawn on the map (decorative but meaningful); polygons in metres.
AREAS = [
    {"kind": "water", "name": "Harbor Bay", "points": [(5950, 0), (7000, 0), (7000, 700), (6500, 640), (6150, 520), (5950, 300)]},
    {"kind": "park", "name": "Riverside Park", "points": [(3980, 2330), (4430, 2290), (4520, 2780), (4000, 2700)]},
    {"kind": "park", "name": "Botanical Garden", "points": [(2050, 350), (2900, 250), (3000, 450), (2550, 520), (1900, 720)]},
    {"kind": "park", "name": "Maple Green", "points": [(1000, 4050), (1450, 4000), (1450, 4300), (1000, 4280)]},
    {"kind": "park", "name": "Campus Lawn", "points": [(6400, 1650), (6800, 1650), (6800, 2350), (6420, 2350)]},
    {"kind": "plaza", "name": "Central Square", "points": [(3180, 2180), (3420, 2180), (3420, 2330), (3180, 2330)]},
]

# POIs: id, name, kind, (x, y), aliases (EN + TR, accent-free; resolve() also normalises accents)
POIS = [
    ("maple_residences", "Maple Residences", "residential", (700, 3990), ["maple residences", "maple homes", "maple houses"]),
    ("hillcrest_residences", "Hillcrest Residences", "residential", (1300, 1380), ["hillcrest", "hillcrest residences", "hillcrest homes"]),
    ("university", "Northgate University", "university", (6300, 2550), ["university", "the university", "uni", "campus", "northgate", "northgate university", "universite", "universiteye", "universiteden", "okul", "kampus"]),
    ("hospital", "City Hospital", "hospital", (5600, 3800), ["hospital", "city hospital", "hastane", "hastaneye", "devlet hastanesi"]),
    ("central_square", "Central Square (City Centre)", "city_centre", (3300, 2250), ["city centre", "city center", "centre", "center", "downtown", "central square", "merkez", "sehir merkezi", "kent merkezi", "meydan"]),
    ("market_square", "Market Square", "landmark", (2450, 1700), ["market", "market square", "pazar", "carsi", "pazar yeri"]),
    ("harbor_mall", "Harbor Mall", "shopping_centre", (5000, 1110), ["mall", "harbor mall", "shopping centre", "shopping center", "avm", "alisveris merkezi"]),
    ("riverside_park", "Riverside Park", "park", (4550, 2500), ["park", "riverside park", "nehir parki"]),
    ("tech_park", "Tech Park (workplace district)", "workplace", (4100, 1000), ["tech park", "work", "office", "workplace", "my office", "is yeri", "isyeri", "ofis", "teknopark"]),
    ("bus_terminal", "Bus Terminal", "bus_terminal", (850, 2250), ["bus terminal", "terminal", "otogar", "bus station", "intercity terminal"]),
    ("old_bridge", "Old Bridge", "landmark", (2500, 3050), ["old bridge", "bridge", "eski kopru", "kopru"]),
    ("city_library", "City Library", "library", (3200, 1400), ["library", "city library", "kutuphane"]),
    ("city_hall", "City Hall", "civic", (3700, 1850), ["city hall", "town hall", "municipality", "belediye", "belediye binasi"]),
    ("science_museum", "Science Museum", "museum", (2850, 1750), ["museum", "science museum", "muze", "bilim muzesi"]),
    ("stadium", "City Stadium", "stadium", (4400, 4200), ["stadium", "city stadium", "stadyum"]),
    ("botanical_garden", "Botanical Garden", "park", (2500, 600), ["botanical garden", "garden", "botanik bahcesi"]),
    ("harbor_pier", "Harbor Pier", "pier", (5900, 380), ["pier", "harbor pier", "ferry", "iskele", "liman"]),
    ("westgate_shops", "Westgate Shops", "shopping", (1500, 1900), ["westgate shops", "westgate", "shops"]),
    ("south_shore_school", "South Shore School", "school", (1700, 3180), ["school", "south shore school", "lise"]),
    ("eastfield_clinic", "Eastfield Clinic", "clinic", (5800, 3330), ["clinic", "eastfield clinic", "saglik ocagi"]),
    ("factory_quarter", "Foundry Quarter", "workplace", (4100, 550), ["foundry", "foundry quarter", "factory", "fabrika"]),
    ("campus_gate", "University Gate", "landmark", (6350, 2000), ["university gate", "campus gate", "universite kapisi"]),
    # metro stations (all share the alias "station", which makes "the station" ambiguous on purpose)
    ("maple_station", "Maple Station (Metro M1)", "metro_station", (1400, 3800), ["maple station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("riverside_station", "Riverside Station (Metro M1)", "metro_station", (2500, 3330), ["riverside station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("central_station", "Central Station (Metro M1/M2)", "metro_station", (3300, 2250), ["central station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("park_station", "Park Station (Metro M1)", "metro_station", (4500, 2200), ["park station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("eastfield_station", "Eastfield Station (Metro M1)", "metro_station", (5200, 2350), ["eastfield station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("university_station", "University Station (Metro M1)", "metro_station", (6300, 2550), ["university station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("westgate_station", "Westgate Station (Metro M2)", "metro_station", (800, 1800), ["westgate station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("market_station", "Market Station (Metro M2)", "metro_station", (2450, 1700), ["market station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("harbor_station", "Harbor Station (Metro M2)", "metro_station", (4800, 1150), ["harbor station", "station", "metro station", "istasyon", "metro istasyonu"]),
    ("pier_station", "Pier Station (Metro M2)", "metro_station", (5500, 1000), ["pier station", "station", "metro station", "istasyon", "metro istasyonu"]),
]

HOME_DEFAULT = "maple_residences"
HOME_CANDIDATES = ["maple_residences", "hillcrest_residences"]

# Transit lines: stops are POI ids. Bus paths follow streets (shortest path, avenues preferred).
LINES = [
    {"id": "B1", "name": "Bus 1 (Maple - University)", "mode": "bus", "headway_min": 10, "fare_credits": 2.0, "dwell_min": 0.5,
     "stops": ["maple_residences", "maple_station", "riverside_station", "central_square", "park_station", "eastfield_station", "university"]},
    {"id": "B2", "name": "Bus 2 (Terminal - Harbor Pier)", "mode": "bus", "headway_min": 12, "fare_credits": 2.0, "dwell_min": 0.5,
     "stops": ["bus_terminal", "westgate_station", "westgate_shops", "market_square", "central_square", "city_hall", "harbor_mall", "harbor_pier"]},
    {"id": "B3", "name": "Bus 3 (Hillcrest - Hospital)", "mode": "bus", "headway_min": 15, "fare_credits": 2.0, "dwell_min": 0.5,
     "stops": ["hillcrest_residences", "market_square", "central_square", "riverside_park", "stadium", "hospital"]},
    {"id": "B4", "name": "Bus 4 (South Shore)", "mode": "bus", "headway_min": 15, "fare_credits": 2.0, "dwell_min": 0.5,
     "stops": ["maple_residences", "south_shore_school", "riverside_station", "eastfield_clinic", "hospital"]},
    {"id": "B5", "name": "Bus 5 (Campus Shuttle)", "mode": "bus", "headway_min": 12, "fare_credits": 2.0, "dwell_min": 0.5,
     "stops": ["harbor_mall", "tech_park", "factory_quarter", "pier_station", "campus_gate", "university", "hospital"]},
    {"id": "M1", "name": "Metro Line M1", "mode": "metro", "headway_min": 6, "fare_credits": 3.5, "dwell_min": 0.5,
     "stops": ["maple_station", "riverside_station", "central_station", "park_station", "eastfield_station", "university_station"]},
    {"id": "M2", "name": "Metro Line M2", "mode": "metro", "headway_min": 8, "fare_credits": 3.5, "dwell_min": 0.5,
     "stops": ["westgate_station", "market_station", "central_station", "harbor_station", "pier_station"]},
]

# Time-dependent traffic model (Phase 3). All rules are fictional simulation settings.
# factor(road, day, time) = baseline(road) x (1 + sum of active rule increases), where each rule's
# increase is drawn once per scenario seed inside its band and varies slightly (bounded, seeded)
# per 15-minute slot without leaving the band. Outside rule windows a bounded seeded variation of
# at most +/-4 % applies. Night hours reduce traffic; the factor never drops below 1.0 (free flow).
TRAFFIC_MODEL = {
    "baseline_by_class": {"avenue": 1.10, "street": 1.06, "side": 1.02, "connector": 1.0},
    "baseline_by_road": {"ASD Avenue": 1.15, "Harbor Boulevard": 1.12, "Old Bridge Road": 1.12},
    "free_variation": 0.04,
    "slot_minutes": 15,
    "ramp_minutes": 30,
    "night": {"from": "22:00", "to": "06:00", "factor": 0.93},
    "rules": [
        # weekday morning peak (inbound commuter corridors)
        {"name": "weekday morning peak", "days": "weekday", "from": "08:00", "to": "10:00", "increase": [0.40, 0.60], "roads": ["ASD Avenue"]},
        {"name": "weekday morning peak", "days": "weekday", "from": "07:30", "to": "09:30", "increase": [0.25, 0.40], "roads": ["Maple Avenue", "Old Bridge Road", "Westgate Avenue"]},
        {"name": "weekday morning peak", "days": "weekday", "from": "07:45", "to": "09:30", "increase": [0.15, 0.30], "roads": ["River Avenue", "Harbor Boulevard", "Eastfield Road", "West Bridge Road"]},
        # weekday lunchtime in the centre
        {"name": "weekday lunchtime", "days": "weekday", "from": "12:00", "to": "14:00", "increase": [0.10, 0.20], "roads": ["Market Street", "Library Street", "Cathedral Lane", "Guild Street"]},
        # weekday evening peak (central and outbound roads)
        {"name": "weekday evening peak", "days": "weekday", "from": "16:30", "to": "19:00", "increase": [0.30, 0.50], "roads": ["Harbor Boulevard", "Library Street", "Market Street", "Old Bridge Road"]},
        {"name": "weekday evening peak", "days": "weekday", "from": "16:45", "to": "18:45", "increase": [0.20, 0.35], "roads": ["ASD Avenue", "River Avenue", "Westgate Avenue", "Maple Avenue", "Northern Boulevard"]},
        # weekend shopping and leisure
        {"name": "weekend shopping", "days": "weekend", "from": "11:00", "to": "19:00", "increase": [0.25, 0.45], "roads": ["Harbor Boulevard", "Pier Road", "Dock Street", "Tech Way"]},
        {"name": "weekend leisure", "days": "weekend", "from": "10:00", "to": "18:00", "increase": [0.10, 0.25], "roads": ["River Avenue", "South Shore Road"]},
        {"name": "Saturday match day", "days": ["Saturday"], "from": "14:00", "to": "18:00", "increase": [0.40, 0.70], "roads": ["Stadium Road", "Maple Avenue"]},
    ],
}

# ---- Transport economics (Phase 4). All coefficients are fictional simulation settings, in
# simulated credits (cr). Documented in docs/DECISIONS.md D-019.
# car cost = base fuel (distance) + congestion fuel (traffic delay) + operating cost (distance)
#            + destination parking;  car time adds origin access and destination parking access.
CAR_COST_MODEL = {
    "fuel_consumption_l_per_100km": 7.0,       # free-flow consumption
    "congestion_extra_l_per_delay_min": 0.03,  # stop-and-go/idling fuel per minute of traffic delay
    "fuel_price_credits_per_l": 3.0,
    "operating_cost_credits_per_km": 0.55,     # wear, tyres, maintenance, depreciation share
    "origin_access_min": 2.0,                  # walk to the car and pull out
}
# Destination parking: (credits per visit, access minutes for finding a space and walking in).
PARKING_BY_KIND = {
    "city_centre": (6.0, 7.0), "university": (5.0, 6.0), "stadium": (5.0, 6.0), "hospital": (4.0, 5.0),
    "civic": (4.0, 5.0), "museum": (4.0, 5.0), "workplace": (4.0, 5.0), "library": (3.0, 4.0),
    "pier": (3.0, 4.0), "landmark": (3.0, 4.0), "clinic": (2.5, 3.0), "school": (2.5, 3.0),
    "metro_station": (2.0, 3.0), "bus_terminal": (2.0, 3.0), "park": (2.0, 3.0),
    "shopping_centre": (1.0, 4.0), "shopping": (1.5, 3.0),
    "residential": (1.0, 1.0),                 # resident permit share
    "default": (2.5, 4.0),
}
TRANSIT_RULES = {
    "fares": {"_comment": "Each boarding pays the line fare; every boarding after the first within the "
                          "transfer window gets the transfer discount (rate x that line's fare).",
              "transfer_discount_rate": 0.5, "transfer_window_min": 60},
    "service": {"_comment": "Lines run between start and end (end after midnight). Waiting time = "
                            "headway x period factor / 2 at the boarding time. First matching period wins.",
                "start": "05:30", "end": "00:30",
                "headway_periods": [
                    {"name": "weekday morning peak", "days": "weekday", "from": "07:00", "to": "10:00", "factor": 0.8},
                    {"name": "weekday evening peak", "days": "weekday", "from": "16:30", "to": "19:00", "factor": 0.8},
                    {"name": "late evening", "days": "all", "from": "23:00", "to": "24:00", "factor": 2.0},
                    {"name": "after midnight", "days": "all", "from": "00:00", "to": "00:30", "factor": 2.0},
                    {"name": "evening", "days": "all", "from": "20:00", "to": "23:00", "factor": 1.5},
                    {"name": "weekend daytime", "days": "weekend", "from": "05:30", "to": "20:00", "factor": 1.25},
                ]},
    "delay_risk": {"_comment": "Possible extra minutes beyond the estimate (simulation estimate, not a "
                               "guarantee). reliability: risk/total < 0.05 high, < 0.15 medium, else low.",
                   "car_per_traffic_delay_min": 0.5, "bus_per_traffic_delay_min": 0.8,
                   "bus_share_of_headway": 0.15, "metro_per_ride_min": 0.03, "metro_per_boarding_min": 0.3,
                   "high_below": 0.05, "medium_below": 0.15},
}

# ---------------------------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------------------------


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def seg_intersection(p1, p2, p3, p4):
    """Return (t, u, point) if segments p1p2 and p3p4 intersect, else None."""
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if abs(d) < 1e-9:
        return None
    t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
        return t, u, (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))
    return None


def project(p, a, b):
    ax, ay = a
    bx, by = b
    L2 = (bx - ax) ** 2 + (by - ay) ** 2
    if L2 == 0:
        return 0.0, a
    t = max(0.0, min(1.0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / L2))
    return t, (ax + t * (bx - ax), ay + t * (by - ay))


# ---------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------


def build() -> dict:
    roads = [{"name": n, "class": c, "pts": [tuple(map(float, p)) for p in pts], "bridge": br} for n, c, pts, br in ROADS]

    # 1) T-junctions: a road end close to another road's segment is moved onto it.
    for r in roads:
        for end_idx in (0, -1):
            p = r["pts"][end_idx]
            best = None
            for o in roads:
                if o is r:
                    continue
                for a, b in zip(o["pts"], o["pts"][1:]):
                    _, q = project(p, a, b)
                    d = dist(p, q)
                    if d < T_JOIN_M and (best is None or d < best[0]):
                        best = (d, q)
            if best and best[0] > 1e-6:
                r["pts"][end_idx] = best[1]

    # 2) collect split points per road segment (crossings with all other road segments)
    splits: dict[tuple[int, int], list[tuple[float, tuple]]] = defaultdict(list)
    segs = [(ri, si, a, b) for ri, r in enumerate(roads) for si, (a, b) in enumerate(zip(r["pts"], r["pts"][1:]))]
    for i in range(len(segs)):
        ri, si, a, b = segs[i]
        for j in range(i + 1, len(segs)):
            rj, sj, c, d = segs[j]
            if ri == rj and abs(si - sj) <= 1:
                continue
            hit = seg_intersection(a, b, c, d)
            if hit:
                t, u, p = hit
                splits[(ri, si)].append((t, p))
                splits[(rj, sj)].append((u, p))
        # also: other roads' control points lying on this segment (touching without crossing)
    for ri, r in enumerate(roads):
        for si, (a, b) in enumerate(zip(r["pts"], r["pts"][1:])):
            for rj, o in enumerate(roads):
                if rj == ri:
                    continue
                for p in o["pts"]:
                    t, q = project(p, a, b)
                    if 0 < t < 1 and dist(p, q) < 1.0:
                        splits[(ri, si)].append((t, q))

    # 3) ordered point lists per road, densified
    road_points: list[list[tuple]] = []
    for ri, r in enumerate(roads):
        pts: list[tuple] = [r["pts"][0]]
        for si, (a, b) in enumerate(zip(r["pts"], r["pts"][1:])):
            inner = sorted(splits.get((ri, si), []))
            seq = [p for t, p in inner if 1e-6 < t < 1 - 1e-6] + [b]
            for p in seq:
                prev = pts[-1]
                L = dist(prev, p)
                if L > DENSIFY_M:
                    k = math.ceil(L / DENSIFY_M)
                    for m in range(1, k):
                        pts.append((prev[0] + (p[0] - prev[0]) * m / k, prev[1] + (p[1] - prev[1]) * m / k))
                pts.append(p)
        road_points.append(pts)

    # 4) global node merge
    nodes: list[dict] = []

    def node_for(p) -> int:
        for idx, n in enumerate(nodes):
            if dist((n["x"], n["y"]), p) < MERGE_M:
                return idx
        nodes.append({"x": p[0], "y": p[1], "roads": set()})
        return len(nodes) - 1

    edges: list[dict] = []
    edge_keys: set[tuple] = set()
    for ri, pts in enumerate(road_points):
        ids = [node_for(p) for p in pts]
        for a, b in zip(ids, ids[1:]):
            if a == b:
                continue
            key = (min(a, b), max(a, b))
            if key in edge_keys:
                continue
            edge_keys.add(key)
            edges.append({"a": a, "b": b, "road": ri})
            nodes[a]["roads"].add(roads[ri]["name"])
            nodes[b]["roads"].add(roads[ri]["name"])

    # 5) attach POIs (insert a node on the nearest edge when not on an existing node)
    poi_node: dict[str, int] = {}
    for pid, name, kind, xy, aliases in POIS:
        p = tuple(map(float, xy))
        near = min(range(len(nodes)), key=lambda i: dist((nodes[i]["x"], nodes[i]["y"]), p))
        if dist((nodes[near]["x"], nodes[near]["y"]), p) <= 60:
            poi_node[pid] = near
            continue
        best = None
        for ei, e in enumerate(edges):
            a, b = (nodes[e["a"]]["x"], nodes[e["a"]]["y"]), (nodes[e["b"]]["x"], nodes[e["b"]]["y"])
            t, q = project(p, a, b)
            d = dist(p, q)
            if best is None or d < best[0]:
                best = (d, ei, q)
        d, ei, q = best
        if d > POI_MAX_OFFSET_M:
            raise SystemExit(f"POI {pid} is {d:.0f} m from the nearest road")
        e = edges[ei]
        nodes.append({"x": q[0], "y": q[1], "roads": {roads[e["road"]]["name"]}})
        new = len(nodes) - 1
        edges[ei] = {"a": e["a"], "b": new, "road": e["road"]}
        edges.append({"a": new, "b": e["b"], "road": e["road"]})
        poi_node[pid] = new

    # 6) ids, names and districts
    poi_names = {poi_node[pid]: name for pid, name, *_ in POIS}
    order = sorted(range(len(nodes)), key=lambda i: (round(nodes[i]["y"] / 200), nodes[i]["x"]))
    node_id = {}
    for k, i in enumerate(order, start=1):
        node_id[i] = f"n{k:03d}"
    for pid, *_ in POIS:  # stable, readable IDs for POI nodes (first POI wins on shared nodes)
        i = poi_node[pid]
        if not node_id[i].startswith("p_"):
            node_id[i] = f"p_{pid}"
    cls_rank = {"avenue": 0, "street": 1, "side": 2, "connector": 3}
    road_class = {r["name"]: r["class"] for r in roads}
    out_nodes = []
    for i, n in enumerate(nodes):
        names = sorted(n["roads"], key=lambda nm: (cls_rank[road_class[nm]], nm))
        if i in poi_names:
            name = poi_names[i]
        elif len(names) >= 2:
            name = f"{names[0]} / {names[1]}"
        else:
            name = names[0] if names else "Junction"
        district = min(DISTRICTS, key=lambda d: dist((d[1], d[2]), (n["x"], n["y"])))[0]
        out_nodes.append({"id": node_id[i], "name": name, "x": round(n["x"]), "y": round(n["y"]), "district": district})

    out_roads = []
    for k, e in enumerate(edges, start=1):
        r = roads[e["road"]]
        out_roads.append({"id": f"r{k:03d}", "name": r["name"], "class": r["class"], "from": node_id[e["a"]],
                          "to": node_id[e["b"]], **({"bridge": True} if r["bridge"] else {})})

    # 7) river crossings must be bridges
    by_id = {n["id"]: n for n in out_nodes}
    for rd in out_roads:
        a, b = by_id[rd["from"]], by_id[rd["to"]]
        for c, d in zip(RIVER, RIVER[1:]):
            if seg_intersection((a["x"], a["y"]), (b["x"], b["y"]), c, d) and not rd.get("bridge"):
                raise SystemExit(f"road {rd['name']} crosses the river without being a bridge")

    # 8) transit lines
    adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    weight = {"avenue": 1.0, "street": 1.15, "side": 1.6, "connector": 2.0}
    for rd in out_roads:
        a, b = by_id[rd["from"]], by_id[rd["to"]]
        w = dist((a["x"], a["y"]), (b["x"], b["y"])) * weight[rd["class"]]
        adj[rd["from"]].append((rd["to"], w))
        adj[rd["to"]].append((rd["from"], w))

    def shortest(s: str, t: str) -> list[str]:
        best = {s: 0.0}
        prev: dict[str, str] = {}
        heap = [(0.0, s)]
        while heap:
            d, u = heapq.heappop(heap)
            if u == t:
                break
            if d > best[u]:
                continue
            for v, w in sorted(adj[u]):
                nd = d + w
                if nd < best.get(v, math.inf) - 1e-9:
                    best[v] = nd
                    prev[v] = u
                    heapq.heappush(heap, (nd, v))
        path = [t]
        while path[-1] != s:
            path.append(prev[path[-1]])
        return list(reversed(path))

    out_lines = []
    for ln in LINES:
        stops = [node_id[poi_node[s]] for s in ln["stops"]]
        entry = {k: v for k, v in ln.items() if k != "stops"} | {"stops": stops}
        if ln["mode"] == "bus":
            entry["segments"] = [shortest(a, b) for a, b in zip(stops, stops[1:])]
        out_lines.append(entry)

    home_node = node_id[poi_node[HOME_DEFAULT]]
    parking = {"default": dict(zip(("credits", "access_min"), PARKING_BY_KIND["default"]))}
    for pid, name, kind, *_ in POIS:
        nid = node_id[poi_node[pid]]
        if nid not in parking:
            credits, access = PARKING_BY_KIND.get(kind, PARKING_BY_KIND["default"])
            parking[nid] = {"credits": credits, "access_min": access, "kind": kind}

    locations = [{"id": f"loc_{pid}", "node": node_id[poi_node[pid]], "name": name, "kind": kind, "aliases": aliases}
                 for pid, name, kind, xy, aliases in POIS]
    # map extent: roads plus drawn areas (the river is clipped to the road extent)
    xs = [n["x"] for n in out_nodes] + [p[0] for a in AREAS for p in a["points"]]
    ys = [n["y"] for n in out_nodes] + [p[1] for a in AREAS for p in a["points"]]
    return {
        "meta": {
            "name": "Northgate (fictional city)",
            "description": "Synthetic medium-sized city generated by scripts/build_city.py. All values are simulated.",
            "units": {"coordinates": "metres", "length": "metres", "fare": "simulated credits"},
            "length_factor": 1.0,
            "bbox": {"min_x": min(xs), "min_y": min(ys), "max_x": max(xs), "max_y": max(ys)},
            "generator": "scripts/build_city.py",
        },
        "simulation": {
            "start_day": "Monday",
            "start_time": "08:15",
            "presets": {"demo": {"seed": 452, "day": "Monday", "time": "08:15"},
                        "test": {"seed": 20261209, "day": "Monday", "time": "08:15"}},
            "home_location_id": f"loc_{HOME_DEFAULT}",
            "home_candidates": [f"loc_{h}" for h in HOME_CANDIDATES],
        },
        "nodes": out_nodes,
        "roads": out_roads,
        "speeds_m_per_min": {"walk": 80, "car": {"avenue": 700, "street": 500, "side": 400, "connector": 300},
                             "bus_factor_of_car": 0.75, "metro": 650},
        "traffic_model": TRAFFIC_MODEL,
        "transit_lines": out_lines,
        "car": {**CAR_COST_MODEL, "parking": parking},
        "transit_rules": TRANSIT_RULES,
        "locations": locations,
        "map": {
            "river": {"name": "Silver River", "points": RIVER, "width_m": 130},
            "areas": AREAS,
            "districts": [{"name": n, "x": x, "y": y} for n, x, y in DISTRICTS],
        },
        "_home_node": home_node,
    }


def main() -> None:
    city = build()
    city.pop("_home_node")
    OUT.write_text(json.dumps(city, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n_int = sum(1 for n in city["nodes"] if n["id"].startswith("n"))
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}: {len(city['nodes'])} nodes ({n_int} plain), "
          f"{len(city['roads'])} road edges, {len({r['name'] for r in city['roads']})} named roads, "
          f"{len(city['locations'])} locations, {len(city['transit_lines'])} transit lines")


if __name__ == "__main__":
    main()
