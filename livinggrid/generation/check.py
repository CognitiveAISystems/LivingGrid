"""What an agent can walk to and touch in a generated scene, by the runtime's own rules."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from livinggrid.household.model.agents import ARM, offsets
from livinggrid.household.model.house import HouseWorld
from livinggrid.core.space import Cell

from livinggrid.household.model.graph import ASSET


def walkable_from(state: HouseWorld, starts: Iterable[Cell], region: set[Cell]) -> dict[Cell, int]:
    """Cells walkable from starts without leaving region, mapped to step distance."""
    walkable = state.house.walkable
    distance = {cell: 0 for cell in starts if cell in region and walkable(cell)}
    queue = deque(distance)
    while queue:
        here = queue.popleft()
        for cell in state.space.neighbours(here):
            if cell in distance or cell not in region or not walkable(cell):
                continue
            distance[cell] = distance[here] + 1
            queue.append(cell)
    return distance


def entrance_doorstep(state: HouseWorld) -> set[Cell]:
    """The walkable outdoor cells right by the front door."""
    grid = state.space
    return {
        cell
        for location in state.house.entrance.cells
        for cell in grid.neighbours(location)
        if grid.room(cell) is None and state.house.walkable(cell)
    }


def unreachable_assets(state: HouseWorld) -> list[int]:
    """Assets no agent standing in the front-door component can touch."""
    grid = state.space
    everywhere = {(x, y) for x in range(grid.width) for y in range(grid.height)}
    zone = state.outdoors.zone
    reached: set[int] = set()
    for cell in walkable_from(state, entrance_doorstep(state), everywhere):
        reached.update(grid.entities_at(cell))
        for pose in grid.poses(cell):
            for front in zone(pose, offsets(ARM)):
                reached.update(grid.entities_at(front))
    return sorted({asset.id for asset in state.of(ASSET)} - reached)

