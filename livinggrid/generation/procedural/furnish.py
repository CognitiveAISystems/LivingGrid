"""The procedural furnisher: assets along each room's walls, out in its floor, on the walls and beside its hosts, then outdoors."""

from __future__ import annotations

import random

from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.house import HouseWorld
from ..base import Furnisher, AssetCounts, SceneGenerationError
from ..check import entrance_doorstep, walkable_from
from .placement import Site, asset_bucket, floor, freestanding, hanging, hosted
from .plot import Plot, box, plots

SHOP_ASSET_TYPE = "shop-shelf"
KERBSIDE_BIN_ASSET_TYPE = "bin"


class ProceduralFurnisher(Furnisher):
    def furnish(self, state: HouseWorld, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> None:
        site = Site(state, config)
        # Hosted assets wait until every host in the house stands.
        queued: list[tuple[Plot, dict[str, int]]] = []
        for room in plots(state):
            if room.title not in assets:
                continue
            # Each piece goes to the placer that owns its type.
            by_bucket: dict[str, dict[str, int]] = {"floor": {}, "free": {}, "hanging": {}, "hosted": {}}
            for asset_type, count in assets[room.title].items():
                by_bucket[asset_bucket(asset_type, config.catalog)][asset_type] = count
            wall_path = floor.place(site, room, by_bucket["floor"], rng)
            freestanding.place(site, room, by_bucket["free"], rng)
            if wall_path and by_bucket["hanging"]:
                hanging.place(site, room, wall_path, by_bucket["hanging"], rng)
                remaining = {k: v for k, v in by_bucket["hanging"].items() if v > 0}
                if remaining:
                    raise SceneGenerationError(
                        f"Room {room.id} ({room.type}) has no wall space left for required hanging assets: {remaining}"
                    )
            queued.append((room, by_bucket["hosted"]))
        hosted.place(site, queued, rng)
        # Both ends of the household's traffic with the outdoors: a shop shelf, a kerbside bin.
        if config.house.shop:
            _place_outdoors(state, config, SHOP_ASSET_TYPE)
        if config.house.kerbside_bin:
            _place_outdoors(state, config, KERBSIDE_BIN_ASSET_TYPE)


def _place_outdoors(state: HouseWorld, config: SceneConfig, asset_type: str) -> None:
    resolved = config.catalog.asset(asset_type)
    base_pos, footprint = _find_spot(state, asset_type, resolved.width, resolved.height)
    state.add_asset(asset_type, base_pos, footprint)


def _find_spot(
    state: HouseWorld, asset_type: str, width: int, height: int
) -> tuple[tuple[int, int], set[tuple[int, int]]]:
    """A spot low and central in the outdoors that leaves it whole.

    Only the outdoors the front door opens onto counts, so a courtyard the rooms
    sealed off is never offered, and the asset may neither block the doorstep
    nor cut a corner of the outdoors away from it.
    """
    grid = state.space
    doorstep = entrance_doorstep(state)
    outdoors = {
        (x, y)
        for x in range(grid.width)
        for y in range(grid.height)
        if state.space.room((x, y)) is None
    }
    yard = walkable_from(state, doorstep, outdoors)

    middle = grid.width // 2
    for x, y in sorted(yard, key=lambda cell: (-cell[1], abs(cell[0] - middle), cell)):
        footprint = box((x, y), (width, height))
        if not footprint <= yard.keys():
            continue
        left = walkable_from(state, doorstep - footprint, outdoors - footprint)
        if not doorstep <= left.keys() or len(left) != len(yard) - len(footprint):
            continue
        if any(cell in left for spot in footprint for cell in grid.neighbours(spot)):
            return (x, y), footprint

    raise SceneGenerationError(
        f"No free ground outside the rooms for {asset_type!r} "
        f"({width}x{height}); reseed or enlarge the grid"
    )

