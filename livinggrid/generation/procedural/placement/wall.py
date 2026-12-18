"""Mounting a passable asset flat on a room wall."""

from __future__ import annotations


from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import TALL, WALL_MOUNTED
from livinggrid.household.model.graph import ASSET, kind
from livinggrid.core.space import STEPS, Cell
from ..plot import Plot, WallSpot, box, front_line, orient_footprint_for_wall
from . import Site
from livinggrid.core.world import Entity


def try_mount(site: Site, room: Plot, spot: WallSpot, asset_type: str, host: frozenset[Cell] = frozenset()) -> Entity | None:
    """Hang an asset flat on the room's wall from a spot, over its host when it has one."""
    spec = site.config.catalog.asset(asset_type)
    if not spec.passable:
        return None
    oriented = orient_footprint_for_wall(spec.width, spec.height, spot.wall, spec.wall_side)
    if oriented is None:
        return None

    base = room.base_at(spot, *oriented)
    footprint = box(base, oriented)
    if not all(room.contains(cell) for cell in footprint):
        return None
    if _covered(site.state, footprint):
        return None
    if footprint & site.passages.get(room.id, set()):
        return None
    line, step = front_line(spot.wall, base, oriented)
    if not _front_is_free(site.state, room, line, step, host):
        return None
    return site.state.add_asset(asset_type, base, footprint, properties=[WALL_MOUNTED], facing=STEPS.index(step))


def _covered(state: HouseWorld, footprint: set[Cell]) -> bool:
    """Whether something already hangs on, or stands tall against, any of these cells."""
    for cell in footprint:
        for entity_id in state.space.entities_at(cell):
            entity = state.entities[entity_id]
            if kind(entity) == ASSET and (WALL_MOUNTED.has(entity) or TALL.has(entity)):
                return True
    return False


def _front_is_free(state: HouseWorld, room: Plot, line: list[Cell], step: Cell, host: frozenset[Cell]) -> bool:
    """Whether an agent can stand in front of the whole face of the asset.

    Hanging it behind the back of a sofa leaves no cell in the room facing
    it, which is a set nobody can ever reach. The host it is mounted over is
    stepped past: one stands in front of the stand, not inside it.
    """
    for cell in line:
        while cell in host:
            cell = (cell[0] + step[0], cell[1] + step[1])
        if not (room.contains(cell) and state.house.walkable(cell)):
            return False
    return True
