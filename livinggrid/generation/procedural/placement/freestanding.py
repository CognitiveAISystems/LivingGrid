"""Assets that need no wall behind them: a table or an armchair stood out in the room.

Runs after the wall walk, so it sees what the walls already hold and settles into the space they left.
"""

from __future__ import annotations

import random


from livinggrid.core.space import Cell
from livinggrid.household.model.space import HouseGrid
from ...base import SceneGenerationError
from ..plot import Plot, box
from . import Site, free_sides_around, keeps_room_reachable


def place(site: Site, room: Plot, required: dict[str, int], rng: random.Random) -> None:
    # Bulkiest first, as on the wall: a table that finds no room at all is
    # a worse scene than a lamp that ends up somewhere unremarkable.
    for asset_type in sorted(required, key=lambda t: _area(site, t), reverse=True):
        for _ in range(required[asset_type]):
            if not _place_one(site, room, asset_type, rng):
                raise SceneGenerationError(f"Room {room.id} ({room.type}) has no open floor for {asset_type!r}")


def _area(site: Site, asset_type: str) -> int:
    spec = site.config.catalog.asset(asset_type)
    return spec.width * spec.height


def _place_one(site: Site, room: Plot, asset_type: str, rng: random.Random) -> bool:
    grid = site.state.space
    passages, reserved = site.passages.get(room.id, set()), site.reserved.get(room.id, {})
    spec = site.config.catalog.asset(asset_type)
    candidates = []
    for width, height in sorted({(spec.width, spec.height), (spec.height, spec.width)}):
        for x in range(room.x_min, room.x_max - width + 2):
            for y in range(room.y_min, room.y_max - height + 2):
                footprint = box((x, y), (width, height))
                if _is_clear(grid, footprint, passages) and free_sides_around(grid, room, (x, y), (width, height)) >= spec.free_sides:
                    candidates.append((_rank(grid, room, footprint, reserved), rng.random(), (x, y), footprint))
    # Reachability floods the room, so it is asked only of the spots that won.
    for _, _, base, footprint in sorted(candidates):
        if keeps_room_reachable(site.state, room, footprint):
            site.state.add_asset(asset_type, base, footprint)
            return True
    return False


def _is_clear(grid: HouseGrid, footprint: set[Cell], passages: set[Cell]) -> bool:
    """Whether the spot is free of assets and of the way through the room.

    The strip a wall asset keeps in front of itself is not in the way: it is the
    space that asset faces, and a coffee table belongs in it. Only the room's own
    passages are off limits.
    """
    if not all(grid.is_free(cell) for cell in footprint):
        return False
    return not footprint & passages


def _rank(grid: HouseGrid, room: Plot, footprint: set[Cell], reserved: dict[Cell, int]) -> tuple[int, int, int]:
    """Where this asset would rather stand.

    Everything placed here is an asset people gather at: it wants the
    floor a sofa or a counter faces, and a gap around it rather than a
    neighbour to lean on, so such pieces form a group instead of a chain.
    """
    on_wall = any(x in (room.x_min, room.x_max) or y in (room.y_min, room.y_max) for x, y in footprint)
    touching = any(not grid.is_free(side) and side not in footprint for cell in footprint for side in grid.neighbours(cell))
    faces_asset = any(cell in reserved for cell in footprint)
    return (0 if faces_asset else 1, 1 if touching else 0, int(on_wall))
