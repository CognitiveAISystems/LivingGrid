"""Floor assets along a room's walls: a walk round the room from its door, each piece keeping the clearance it needs."""

from __future__ import annotations

import random


from livinggrid.household.catalog import AssetDef, Catalog
from livinggrid.core.space import STEPS, Cell
from livinggrid.household.model.house import HouseWorld
from ...base import SceneGenerationError
from ..plot import Plot, WallSpot, box, front_line, orient_footprint_for_wall
from . import Site, asset_bucket, free_sides_around, keeps_room_reachable


WALL_WALK_START_OFFSET_MIN = 2
WALL_WALK_START_OFFSET_MAX = 6
WALL_WALK_END_OFFSET_MIN = 2
WALL_WALK_END_OFFSET_MAX = 6
FRONT_CLEARANCE_DEPTH = 4
# How much of that lane is held against later arrivals. Neighbours share a lane —
# the strip in front of a basin is the strip in front of the toilet beside it —
# so reserving the whole depth for each of them empties a small room out.
FRONT_RESERVE_DEPTH = 2
# How wide the elbow room beside an asset is, when its free sides ask for any.
SIDE_CLEARANCE_MIN = 1
SIDE_CLEARANCE_MAX = 2
# Wall charged beyond what the assets cover, for the corners no asset may
# straddle. A run of cabinets stands shoulder to shoulder, so this is per room,
# not per asset. It is also what keeps a room whose perimeter merely adds up
# from stranding its last small asset, so it is bought back a little at a time:
# every cell here widens each room that is short of wall rather than of floor.
WALL_SLACK = 10
# How much floor a room needs per cell of the assets standing on it. Lanes are
# shared — two runs facing each other across a room use the same middle — so
# this is charged against footprints, not against footprints plus a lane each.
# It is the dial on how full a room is: a room ends up about 1/this furnished.
FLOOR_AREA_HEADROOM = 2.8


def asset_wall_span(spec: AssetDef) -> int:
    """How much wall the asset stands against."""
    if spec.wall_side == "short":
        return min(spec.width, spec.height)
    return max(spec.width, spec.height)


def room_floor_demand(counts: dict[str, int], catalog: Catalog) -> tuple[int, int, int]:
    """What a room's assets ask of its rectangle: shortest side, area, perimeter.

    Wall and floor are separate scarcities. Only what stands against a wall asks
    for perimeter, and for a side deep enough to hold it and the lane it faces;
    everything resting on the floor, chairs included, asks for area.
    """
    side = 0
    footprint = 0
    # The walk throws away both its ends, and the room keeps its slack.
    perimeter = WALL_WALK_START_OFFSET_MAX + WALL_WALK_END_OFFSET_MAX + WALL_SLACK
    for asset_type, count in counts.items():
        bucket = asset_bucket(asset_type, catalog)
        if bucket == "hanging":
            continue
        spec = catalog.asset(asset_type)
        footprint += spec.width * spec.height * count
        if bucket != "floor":
            continue
        along = asset_wall_span(spec) + max(0, spec.free_sides - 1) * SIDE_CLEARANCE_MAX
        depth = spec.width + spec.height - asset_wall_span(spec)
        clearance = FRONT_CLEARANCE_DEPTH if spec.free_sides > 0 else 0
        side = max(side, along, depth + clearance)
        perimeter += along * count
    return side, int(FLOOR_AREA_HEADROOM * footprint), perimeter


def place(site: Site, room: Plot, required: dict[str, int], rng: random.Random) -> list[Cell]:
    """Stand the room's floor assets along its walls; the path round the walls."""
    wall_path = room.wall_path()
    door_anchor = _entry_anchor(site.state, room)
    door_idx = wall_path.index(door_anchor) if door_anchor in wall_path else 0
    start_offset = rng.randint(WALL_WALK_START_OFFSET_MIN, WALL_WALK_START_OFFSET_MAX)
    end_offset = rng.randint(WALL_WALK_END_OFFSET_MIN, WALL_WALK_END_OFFSET_MAX)
    if len(wall_path) - start_offset - end_offset <= 0:
        if any(required.values()):
            raise SceneGenerationError(f"Room {room.id} ({room.type}) too small for wall-walk placement")
        return wall_path

    direction = rng.choice([1, -1])
    walk = [wall_path[(door_idx + direction * i) % len(wall_path)] for i in range(start_offset, len(wall_path) - end_offset)]
    site.passages[room.id] = set(_passage_front_cells(site.state, room))
    site.reserved[room.id] = {}
    _walk_laps(site, room, walk, required, rng)

    remaining = {k: v for k, v in required.items() if v > 0}
    if remaining:
        raise SceneGenerationError(f"Room {room.id} ({room.type}) has no wall space left for required assets: {remaining}")
    return wall_path


def _walk_laps(site: Site, room: Plot, walk: list[Cell], required: dict[str, int], rng: random.Random) -> None:
    """Walk the perimeter until a whole lap places nothing.

    An asset that did not fit at one anchor may fit behind another that has
    since moved the walk along, and a single sparse lap left large assets homeless.
    """
    placed_any = True
    while placed_any:
        placed_any = False
        cursor = 0
        while cursor < len(walk):
            next_cell = walk[cursor + 1] if cursor + 1 < len(walk) else None
            spot = room.spot(walk[cursor], next_cell)
            placed_len = None if spot is None else _place_at(site, room, spot, required, rng)
            if placed_len is None:
                cursor += 1
                continue
            placed_any = True
            cursor += placed_len


def _place_at(site: Site, room: Plot, spot: WallSpot, required: dict[str, int], rng: random.Random) -> int | None:
    """Stand the first required asset that fits at this spot; how far along the wall it reaches."""
    # Bulkiest first: a shelf fits wherever a sofa would have, so letting
    # the small ones take anchors first leaves the sofa homeless.
    for asset_type in sorted((t for t, count in required.items() if count > 0), key=lambda t: _span(site, t), reverse=True):
        placed_len = _try_place(site, room, spot, asset_type, rng)
        if placed_len is not None:
            required[asset_type] -= 1
            return placed_len
    return None


def _span(site: Site, asset_type: str) -> tuple[int, int]:
    spec = site.config.catalog.asset(asset_type)
    return (max(spec.width, spec.height), spec.width * spec.height)


def _try_place(site: Site, room: Plot, spot: WallSpot, asset_type: str, rng: random.Random) -> int | None:
    spec = site.config.catalog.asset(asset_type)
    oriented = orient_footprint_for_wall(spec.width, spec.height, spot.wall, spec.wall_side)
    if oriented is None:
        return None

    base = room.base_at(spot, *oriented)
    footprint = box(base, oriented)
    line, step = front_line(spot.wall, base, oriented)
    grid = site.state.space
    passages, reserved = site.passages[room.id], site.reserved[room.id]
    blocks_movement = not spec.passable

    if not all(room.contains(cell) for cell in footprint):
        return None
    if blocks_movement and not all(grid.is_free(cell) for cell in footprint):
        return None
    if footprint & passages or any(cell in reserved for cell in footprint):
        return None
    if free_sides_around(grid, room, base, oriented) < spec.free_sides:
        return None
    if spec.free_sides > 0 and not all(room.contains(cell) and grid.is_free(cell) for cell in _ahead(line, step, FRONT_CLEARANCE_DEPTH)):
        return None
    if blocks_movement and not keeps_room_reachable(site.state, room, footprint):
        return None

    asset = site.state.add_asset(asset_type, base, footprint, facing=STEPS.index(step))
    keep_clear = _side_clearance_cells(room, spot.wall, base, oriented, spec.free_sides, rng)
    if spec.free_sides > 0:
        keep_clear |= {cell for cell in _ahead(line, step, FRONT_RESERVE_DEPTH) if room.contains(cell)}
    for cell in keep_clear - passages:
        reserved.setdefault(cell, asset.id)
    return oriented[0] if spot.wall in {"top", "bottom"} else oriented[1]


def _ahead(line: list[Cell], step: Cell, depth: int) -> list[Cell]:
    """The cells `depth` deep in front of a line, stepping away from the wall."""
    return [(fx + step[0] * k, fy + step[1] * k) for fx, fy in line for k in range(depth)]


def _side_clearance_cells(room: Plot, wall: str, base: Cell, size: tuple[int, int], free_sides: int, rng: random.Random) -> set[Cell]:
    """The elbow room beside an asset: a strip per side it holds free besides its front.

    A built-in asset asks for its front only, so a kitchen run stands
    shoulder to shoulder; a table or a bed keeps a neighbour off its flank.
    """
    strips = free_sides - 1
    if strips <= 0:
        return set()
    (x0, y0), (w, h) = base, size
    width = rng.randint(SIDE_CLEARANCE_MIN, SIDE_CLEARANCE_MAX)
    before = range(-width, 0)
    after = range(0, width)
    offsets = [before, after] if strips > 1 else [rng.choice([before, after])]
    cells: set[Cell] = set()
    for offset in offsets:
        for k in offset:
            if wall in {"top", "bottom"}:
                x = x0 + k if k < 0 else x0 + w + k
                cells |= {(x, y) for y in range(y0, y0 + h)}
            else:
                y = y0 + k if k < 0 else y0 + h + k
                cells |= {(x, y) for x in range(x0, x0 + w)}
    return {cell for cell in cells if room.contains(cell)}


def _entry_anchor(state: HouseWorld, room: Plot) -> Cell:
    """The room cell just inside its first door, else inside an open span, else its corner."""
    floor = state.room(room.id)
    doorways = state.house.doorways
    doors = [doorway.cells for doorway in doorways if doorway.door]
    spans = frozenset().union(*(doorway.cells for doorway in doorways if not doorway.door))
    for passage in [*doors, spans]:
        for cell in sorted(passage):
            inside = floor.inside(cell, 1)
            if inside:
                return inside[0]
    return (room.x_min, room.y_min)


def _passage_front_cells(state: HouseWorld, room: Plot) -> set[Cell]:
    """The cells inside the room that every door and open span needs kept clear.

    A door needs a landing two deep to step through. An open span is a whole
    missing wall, and holding two rows of a room clear along it costs more
    floor than the opening is worth — its own line of cells is enough.
    """
    floor = state.room(room.id)
    return {cell for doorway in state.house.doorways for passage in doorway.cells for cell in floor.inside(passage, 2 if doorway.door else 1)}
