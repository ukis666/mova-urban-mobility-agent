"""Simulation world state: scenario (seed), clock and immutable snapshots (Phase 3).

- A *scenario* is a seed plus mode ("random", "demo", "test"). Every fresh simulation session in
  random mode gets a new seed; demo and test modes use fixed presets from the city data.
- The *clock* holds a simulated week time (day index 0=Monday .. 6=Sunday, minute of day). It
  advances only when running (wall-clock elapsed x speed) or through explicit actions; reading it
  never changes the traffic realisation.
- A *snapshot* freezes (scenario, day, minute) for one calculation. Its `revision` string
  (scenario_id/Day-HHMM) identifies the world state: the same seed, time and configuration give the
  same revision and the same traffic. Every route result carries the revision it was computed on.
- The active state is persisted to runtime/simulation_state.json (so a restart can resume it with
  MOVA_SIM_RESUME=1); a browser refresh never changes it because it lives in the MCP server.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from mova.domain.traffic_model import (DAYS, MIN_PER_DAY, TrafficModel, day_type, hhmm_to_min, min_to_hhmm,
                                       model_for, period_label)

MODES = ("random", "demo", "test")
SPEEDS = (1, 60, 300, 900)            # simulated seconds per real second (1x .. 15 min/s)
MAX_ADVANCE_MIN = 7 * MIN_PER_DAY


class WorldError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def as_result(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message}}


@dataclass(frozen=True)
class Snapshot:
    """Immutable world state used for one calculation."""
    scenario_id: str
    seed: int
    mode: str
    day: int              # 0 = Monday
    minute: int           # minute of day
    model: TrafficModel = field(repr=False, compare=False)

    @property
    def day_name(self) -> str:
        return DAYS[self.day]

    @property
    def time(self) -> str:
        return min_to_hhmm(self.minute)

    @property
    def revision(self) -> str:
        return f"{self.scenario_id}/{self.day_name[:3]}-{self.time.replace(':', '')}"

    def factor(self, road_name: str, road_class: str, minutes_after: float = 0.0) -> float:
        """Traffic factor for a road, `minutes_after` the snapshot time (time-dependent routing)."""
        total = self.minute + int(minutes_after)
        return self.model.factor(road_name, road_class, (self.day + total // MIN_PER_DAY) % 7, total % MIN_PER_DAY)

    def at(self, day: int | None = None, minute: int | None = None) -> "Snapshot":
        """Same scenario at another time (what-if calculations)."""
        return Snapshot(self.scenario_id, self.seed, self.mode, self.day if day is None else day,
                        self.minute if minute is None else minute, self.model)

    def describe(self) -> dict:
        return {"scenario_id": self.scenario_id, "seed": self.seed, "mode": self.mode,
                "day": self.day_name, "day_type": day_type(self.day), "time": self.time,
                "period": period_label(self.day, self.minute), "revision": self.revision}


@dataclass
class _State:
    mode: str
    seed: int
    scenario_id: str
    week_minute: float          # minutes since Monday 00:00 at the anchor
    anchor_wall: float          # wall-clock time of the anchor
    running: bool = False
    speed: int = 60


def _scenario_id(mode: str, seed: int) -> str:
    return {"demo": "DEMO", "test": "TEST"}.get(mode, "SC") + f"-{seed}"


class World:
    """The single authority for simulation time and scenario (lives in the MCP server)."""

    def __init__(self, traffic_config: dict, presets: dict, start_day: str = "Monday", start_time: str = "08:15",
                 mode: str = "random", state_file: Path | None = None, clock: Callable[[], float] = time.time,
                 seed: int | None = None, resume: bool = False):
        self.config = traffic_config
        self.presets = presets
        self.start = (DAYS.index(start_day), hhmm_to_min(start_time))
        self.state_file = state_file
        self.clock = clock
        if resume and state_file and state_file.exists():
            try:
                raw = json.loads(state_file.read_text(encoding="utf-8"))
                self.state = _State(**{k: raw[k] for k in _State.__dataclass_fields__})
                self.state.anchor_wall = self.clock()
                return
            except (ValueError, KeyError, TypeError):
                pass
        self.state = self._fresh(mode, seed)
        self._save()

    # ---- construction -----------------------------------------------------------------------
    def _fresh(self, mode: str, seed: int | None = None) -> _State:
        if mode not in MODES:
            raise WorldError("invalid_mode", f"Mode must be one of {list(MODES)}.")
        if mode in ("demo", "test"):
            p = self.presets[mode]
            day, minute, seed = DAYS.index(p["day"]), hhmm_to_min(p["time"]), int(p["seed"])
        else:
            day, minute = self.start
            seed = int(seed) if seed is not None else secrets.randbelow(900_000) + 100_000
        return _State(mode, seed, _scenario_id(mode, seed), day * MIN_PER_DAY + minute, self.clock())

    @classmethod
    def from_city(cls, city_raw: dict, state_file: Path | None = None) -> "World":
        sim = city_raw["simulation"]
        return cls(city_raw["traffic_model"], sim["presets"], sim.get("start_day", "Monday"),
                   sim.get("start_time", "08:15"), mode=os.environ.get("MOVA_SIM_MODE", "random").strip().lower(),
                   state_file=state_file, resume=os.environ.get("MOVA_SIM_RESUME", "") == "1")

    # ---- clock ------------------------------------------------------------------------------
    def _week_minute_now(self) -> float:
        s = self.state
        if not s.running:
            return s.week_minute
        return s.week_minute + (self.clock() - s.anchor_wall) * s.speed / 60.0

    def _rebase(self) -> None:
        self.state.week_minute = self._week_minute_now() % (7 * MIN_PER_DAY)
        self.state.anchor_wall = self.clock()

    def snapshot(self) -> Snapshot:
        wm = int(self._week_minute_now()) % (7 * MIN_PER_DAY)
        s = self.state
        return Snapshot(s.scenario_id, s.seed, s.mode, wm // MIN_PER_DAY, wm % MIN_PER_DAY,
                        model_for(self.config, s.seed))

    def status(self) -> dict:
        snap = self.snapshot()
        return {**snap.describe(), "running": self.state.running, "speed": self.state.speed,
                "speed_options": list(SPEEDS), "modes": list(MODES)}

    # ---- actions ----------------------------------------------------------------------------
    def play(self, speed: int | None = None) -> dict:
        self._rebase()
        if speed is not None:
            self.set_speed(speed)
        self.state.running = True
        return self._commit()

    def pause(self) -> dict:
        self._rebase()
        self.state.running = False
        return self._commit()

    def set_speed(self, speed: int) -> dict:
        if int(speed) not in SPEEDS:
            raise WorldError("invalid_speed", f"Speed must be one of {list(SPEEDS)} simulated seconds per second.")
        self._rebase()
        self.state.speed = int(speed)
        return self._commit()

    def advance(self, minutes: int) -> dict:
        minutes = int(minutes)
        if not 0 < minutes <= MAX_ADVANCE_MIN:
            raise WorldError("invalid_advance", f"Advance must be between 1 and {MAX_ADVANCE_MIN} minutes.")
        self._rebase()
        self.state.week_minute = (self.state.week_minute + minutes) % (7 * MIN_PER_DAY)
        return self._commit()

    def set_time(self, day: str | None = None, time_hhmm: str | None = None) -> dict:
        self._rebase()
        cur_day, cur_min = divmod(int(self.state.week_minute), MIN_PER_DAY)
        if day is not None:
            names = {d.lower(): i for i, d in enumerate(DAYS)}
            if day.strip().lower() not in names:
                raise WorldError("invalid_day", f"Day must be one of {list(DAYS)}.")
            cur_day = names[day.strip().lower()]
        if time_hhmm is not None:
            try:
                cur_min = hhmm_to_min(time_hhmm)
                if not 0 <= cur_min < MIN_PER_DAY:
                    raise ValueError
            except (ValueError, AttributeError):
                raise WorldError("invalid_time", "Time must be HH:MM (24-hour).") from None
        self.state.week_minute = cur_day * MIN_PER_DAY + cur_min
        return self._commit()

    def new_scenario(self, mode: str | None = None, seed: int | None = None) -> dict:
        """Start a new scenario. Random mode draws a new seed; demo/test reload their presets.
        The clock returns to the mode's start time and is paused."""
        mode = (mode or self.state.mode).strip().lower()
        speed = self.state.speed
        self.state = self._fresh(mode, seed)
        self.state.speed = speed
        return self._commit()

    def _commit(self) -> dict:
        self._save()
        return self.status()

    def _save(self) -> None:
        if not self.state_file:
            return
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            data = asdict(self.state) | {"saved_at_status": self.snapshot().describe()}
            self.state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass  # persistence is best-effort; the in-memory state stays authoritative
