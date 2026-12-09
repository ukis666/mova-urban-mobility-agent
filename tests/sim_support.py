"""Shared fixed-seed simulation helpers for tests (Test Mode preset: seed 20261209, Monday 08:15)."""

from functools import partial

from mova.domain.city import get_city
from mova.domain.routing import calculate_options, compare_options
from mova.domain.world import World


def make_world(clock=None, mode: str = "test", seed: int | None = None) -> World:
    raw = get_city().raw
    kwargs = {"clock": clock} if clock else {}
    return World(raw["traffic_model"], raw["simulation"]["presets"], raw["simulation"]["start_day"],
                 raw["simulation"]["start_time"], mode=mode, seed=seed, **kwargs)


SNAP = make_world().snapshot()
calc = partial(calculate_options, world=SNAP)
compare = partial(compare_options, world=SNAP)
