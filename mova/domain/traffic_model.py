"""Time-dependent, seeded traffic model (Phase 3). Pure functions of (seed, road, day, minute).

factor(road, day, minute) = baseline(road) x (1 + sum of active rule increases)   [rule active]
                          = baseline(road) x (1 + e)                              [no rule active]
then x night factor during night hours, and never below 1.0 (free flow).

- Rule increases are drawn once per (seed, rule, road) uniformly inside the rule's band and get a
  small bounded per-slot wobble that is clamped back into the band, so e.g. ASD Avenue stays
  40-60 % above its baseline on weekday mornings 08:00-10:00 for every seed.
- Outside rule windows, e is a bounded seeded variation (|e| <= free_variation) per 15-minute slot.
- Outside a rule window the increase ramps linearly over `ramp_minutes` (smooth peak edges).
- No global random state is used: values depend only on their inputs (reproducible).
All rules and coefficients live in the city data (`traffic_model`) and are fictional.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MIN_PER_DAY = 24 * 60


def day_type(day_index: int) -> str:
    return "weekend" if day_index % 7 >= 5 else "weekday"


def hhmm_to_min(value: str) -> int:
    h, m = value.split(":")
    return int(h) * 60 + int(m)


def min_to_hhmm(minute: int) -> str:
    minute = int(minute) % MIN_PER_DAY
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _unit(*parts) -> float:
    """Deterministic pseudo-random number in [0, 1) from the given parts (stable across runs)."""
    h = hashlib.sha256(":".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big") / 2**64


@dataclass(frozen=True)
class Rule:
    name: str
    days: tuple[int, ...]
    start: int
    end: int
    lo: float
    hi: float
    roads: frozenset[str]


def _parse_days(spec) -> tuple[int, ...]:
    if spec == "weekday":
        return (0, 1, 2, 3, 4)
    if spec == "weekend":
        return (5, 6)
    return tuple(DAYS.index(d) for d in spec)


class TrafficModel:
    def __init__(self, config: dict, seed: int):
        self.seed = int(seed)
        self.baseline_class = dict(config["baseline_by_class"])
        self.baseline_road = dict(config.get("baseline_by_road", {}))
        self.free_variation = float(config.get("free_variation", 0.04))
        self.slot = int(config.get("slot_minutes", 15))
        self.ramp = int(config.get("ramp_minutes", 30))
        night = config.get("night") or {}
        self.night_from = hhmm_to_min(night["from"]) if night else None
        self.night_to = hhmm_to_min(night["to"]) if night else None
        self.night_factor = float(night.get("factor", 1.0)) if night else 1.0
        self.rules = [
            Rule(r["name"], _parse_days(r["days"]), hhmm_to_min(r["from"]), hhmm_to_min(r["to"]),
                 float(r["increase"][0]), float(r["increase"][1]), frozenset(r["roads"]))
            for r in config["rules"]
        ]
        self._cache: dict[tuple, float] = {}

    # ---- components -------------------------------------------------------------------------
    def baseline(self, road_name: str, road_class: str) -> float:
        return float(self.baseline_road.get(road_name, self.baseline_class.get(road_class, 1.0)))

    def _rule_increase(self, idx: int, rule: Rule, road: str, day: int, minute: int) -> tuple[float, bool]:
        """(increase, inside_window) for one rule; 0 when the rule does not apply."""
        if road not in rule.roads or day not in rule.days:
            return 0.0, False
        draw = rule.lo + (rule.hi - rule.lo) * _unit(self.seed, "rule", idx, road)
        slot = minute // self.slot
        wobble = (_unit(self.seed, "wobble", idx, road, day, slot) - 0.5) * 0.06
        inc = min(rule.hi, max(rule.lo, draw + wobble))
        if rule.start <= minute < rule.end:
            return inc, True
        dist = rule.start - minute if minute < rule.start else minute - rule.end + 1
        if 0 < dist <= self.ramp:
            return inc * (1 - dist / (self.ramp + 1)), False
        return 0.0, False

    def _is_night(self, minute: int) -> bool:
        if self.night_from is None:
            return False
        if self.night_from > self.night_to:
            return minute >= self.night_from or minute < self.night_to
        return self.night_from <= minute < self.night_to

    # ---- public API -------------------------------------------------------------------------
    def factor(self, road_name: str, road_class: str, day: int, minute: int) -> float:
        """Travel-time multiplier for road vehicles (car, bus); 1.0 = free flow."""
        key = (road_name, day % 7, int(minute) % MIN_PER_DAY)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        day, minute = key[1], key[2]
        base = self.baseline(road_name, road_class)
        total, inside = 0.0, False
        for idx, rule in enumerate(self.rules):
            inc, win = self._rule_increase(idx, rule, road_name, day, minute)
            total += inc
            inside = inside or win
        if inside or total > 0:
            f = base * (1 + total)
        else:
            e = (_unit(self.seed, "free", road_name, day, minute // self.slot) - 0.5) * 2 * self.free_variation
            f = base * (1 + e)
        if self._is_night(minute):
            f *= self.night_factor
        f = round(max(1.0, f), 3)
        self._cache[key] = f
        return f

    def explain(self, road_name: str, road_class: str, day: int, minute: int) -> dict:
        """Factor plus its components (for tools and the dashboard)."""
        base = self.baseline(road_name, road_class)
        active = []
        for idx, rule in enumerate(self.rules):
            inc, win = self._rule_increase(idx, rule, road_name, day % 7, int(minute) % MIN_PER_DAY)
            if inc > 0:
                active.append({"profile": rule.name, "increase_percent": round(inc * 100),
                               "window": f"{min_to_hhmm(rule.start)}-{min_to_hhmm(rule.end)}",
                               "phase": "peak" if win else "ramp"})
        f = self.factor(road_name, road_class, day, minute)
        return {"travel_time_factor": f, "baseline_factor": base,
                "change_vs_baseline_percent": round((f / base - 1) * 100), "active_profiles": active,
                "night_reduction": self._is_night(int(minute) % MIN_PER_DAY)}


@lru_cache(maxsize=16)
def _model_cached(config_key: str, seed: int, config_json: str) -> TrafficModel:
    import json
    return TrafficModel(json.loads(config_json), seed)


def model_for(config: dict, seed: int) -> TrafficModel:
    import json
    blob = json.dumps(config, sort_keys=True)
    return _model_cached(hashlib.sha1(blob.encode()).hexdigest(), int(seed), blob)


def period_label(day: int, minute: int) -> str:
    """Human-readable period of the simulated day (for the dashboard and tools)."""
    m = int(minute) % MIN_PER_DAY
    if day_type(day) == "weekend":
        if 11 * 60 <= m < 19 * 60:
            return "weekend daytime (shopping and leisure traffic)"
        return "weekend, quiet" if (m >= 22 * 60 or m < 7 * 60) else "weekend"
    if 7 * 60 + 30 <= m < 10 * 60:
        return "weekday morning peak"
    if 16 * 60 + 30 <= m < 19 * 60:
        return "weekday evening peak"
    if 12 * 60 <= m < 14 * 60:
        return "weekday lunchtime"
    if m >= 22 * 60 or m < 6 * 60:
        return "night"
    return "weekday off-peak"
