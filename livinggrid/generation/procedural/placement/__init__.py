"""Shared questions the asset placers ask of a room."""

from __future__ import annotations

from dataclasses import dataclass, field

from livinggrid.household.catalog import Catalog, SceneConfig
from livinggrid.household.model.house import HouseWorld
from livinggrid.core.space import Cell
from livinggrid.household.model.space import HouseGrid
from ...check import walkable_from
from ..plot import Plot


# An asset that keeps three sides clear was never going to find a wall that
# suits it: a wall takes one side away. Such a piece belongs in the open.
FREE_STANDING_SIDES = 3


@dataclass
class Site:
    """What every placer works on: the house, its config, and per room the cells kept clear.

    `passages` are the cells in front of a room's doorways; `reserved` are the cells an asset keeps clear before it, by the asset's id.
    """

    state: HouseWorld
    config: SceneConfig
    passages: dict[int, set[Cell]] = field(default_factory=dict)
    reserved: dict[int, dict[Cell, int]] = field(default_factory=dict)


def free_sides_around(grid: HouseGrid, room: Plot, base: Cell, size: tuple[int, int]) -> int:
    """How many of the footprint's four sides are clear room floor.

    What an asset declares as `free_sides` is elbow room it needs whichever
    placer puts it down: a dining table with three clear sides is a table its
    chairs can be drawn up to.
    """
    (x0, y0), (w, h) = base, size
    sides = [
        [(x, y0 - 1) for x in range(x0, x0 + w)],
        [(x, y0 + h) for x in range(x0, x0 + w)],
        [(x0 - 1, y) for y in range(y0, y0 + h)],
        [(x0 + w, y) for y in range(y0, y0 + h)],
    ]
    return sum(1 for cells in sides if all(room.contains(c) and grid.is_free(c) for c in cells))


def asset_bucket(asset_type: str, catalog: Catalog) -> str:
    """Which placer owns this asset: a host surface, the wall, the walk, or open floor."""
    spec = catalog.asset(asset_type)
    if spec.host_types:
        return "hosted"
    if spec.passable:
        return "hanging"
    return "free" if spec.free_sides >= FREE_STANDING_SIDES else "floor"


def keeps_room_reachable(state: HouseWorld, room: Plot, footprint: set[Cell]) -> bool:
    """Whether the room survives a blocking asset landing on footprint.

    The floor has to stay one piece, and every blocking asset in the room, the new one
    included, has to keep a floor cell beside it to be used from. Asked before the asset is spawned.
    """
    free = {cell for cell in room.cells() if state.house.walkable(cell)} - footprint
    if not free:
        return False
    component = walkable_from(state, [min(free)], free)
    if len(component) != len(free):
        return False
    standing_room: dict[int | None, set[Cell]] = {None: footprint}
    for cell in room.cells():
        blocker = state.space.blocker(cell)
        if blocker is not None and not state.house.walkable(cell):
            standing_room.setdefault(blocker, set()).add(cell)
    # The reach zone always holds the cell straight ahead, so a neighbour on the floor is the whole test.
    return all(any(side in component for cell in cells for side in state.space.neighbours(cell)) for cells in standing_room.values())
