"""Hanging passable assets on a room's walls, over what already stands there when it can."""

from __future__ import annotations

import random

from livinggrid.household.model.objects import WALL_MOUNTED
from livinggrid.household.model.graph import ASSET
from livinggrid.core.space import Cell
from ..plot import Plot
from . import Site
from .wall import try_mount

HANGING_PLACEMENT_ATTEMPTS_PER_ITEM = 250


def place(site: Site, room: Plot, wall_path: list[Cell], required: dict[str, int], rng: random.Random) -> None:
    wall_path_set = set(wall_path)
    # Above something that already stands at the wall reads better than a
    # bare stretch of it, so that is tried first.
    preferred = [
        cell
        for asset in site.state.of(ASSET)
        if not WALL_MOUNTED.has(asset)
        for cell in site.state.space.locations(asset.id) & wall_path_set
    ]
    groups = [preferred] if preferred else []
    groups.append(wall_path)
    for asset_type in list(required):
        while required.get(asset_type, 0) > 0:
            if not any(_mount_somewhere(site, room, wall_path, cells, asset_type, rng) for cells in groups):
                break
            required[asset_type] -= 1


def _mount_somewhere(site: Site, room: Plot, wall_path: list[Cell], cells: list[Cell], asset_type: str, rng: random.Random) -> bool:
    for _ in range(HANGING_PLACEMENT_ATTEMPTS_PER_ITEM):
        spot = room.spot_on(wall_path, rng.choice(cells))
        if spot is not None and try_mount(site, room, spot, asset_type) is not None:
            return True
    return False
