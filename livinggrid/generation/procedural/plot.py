"""A room as the procedural furnisher sees it: a floor rectangle, its walls, and how a footprint lies against them."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from livinggrid.household.model.house import HouseWorld
from livinggrid.core.space import Cell


@dataclass(frozen=True)
class WallSpot:
    """A place on a wall to start laying an asset out from: which wall, the way along it, and the cell."""

    wall: str
    along_dir: Cell
    start_cell: Cell


@dataclass
class Plot:
    """A room's floor rectangle, walls excluded, with the room's plan name and, once the room exists, its id and type."""

    x_min: int
    y_min: int
    x_max: int
    y_max: int
    title: str = ""
    id: int | None = None
    type: str = ""

    def cells(self) -> Iterator[Cell]:
        for y in range(self.y_min, self.y_max + 1):
            for x in range(self.x_min, self.x_max + 1):
                yield (x, y)

    def contains(self, cell: Cell) -> bool:
        return self.x_min <= cell[0] <= self.x_max and self.y_min <= cell[1] <= self.y_max

    def wall_path(self) -> list[Cell]:
        """The floor's outer ring, clockwise from its top-left corner."""
        top = [(x, self.y_min) for x in range(self.x_min, self.x_max + 1)]
        right = [(self.x_max, y) for y in range(self.y_min + 1, self.y_max + 1)]
        bottom = [(x, self.y_max) for x in range(self.x_max - 1, self.x_min - 1, -1)]
        left = [(self.x_min, y) for y in range(self.y_max - 1, self.y_min, -1)]
        return top + right + bottom + left

    def spot(self, cell: Cell, next_cell: Cell | None) -> WallSpot | None:
        """The wall a ring cell lies on, walking on towards the next cell; None off the ring."""
        x, y = cell
        dx = 0 if next_cell is None else int(next_cell[0] - x)
        dy = 0 if next_cell is None else int(next_cell[1] - y)
        candidates: list[tuple[str, bool, Cell]] = []
        if dx:
            sx = 1 if dx > 0 else -1
            candidates += [("top", y == self.y_min, (sx, 0)), ("bottom", y == self.y_max, (sx, 0))]
        if dy:
            sy = 1 if dy > 0 else -1
            candidates += [("left", x == self.x_min, (0, sy)), ("right", x == self.x_max, (0, sy))]
        candidates += [
            ("top", y == self.y_min, (1, 0)),
            ("bottom", y == self.y_max, (-1, 0)),
            ("left", x == self.x_min, (0, 1)),
            ("right", x == self.x_max, (0, -1)),
        ]
        return next((WallSpot(wall, step, cell) for wall, on_wall, step in candidates if on_wall), None)

    def spot_on(self, wall_path: list[Cell], cell: Cell) -> WallSpot | None:
        """The spot a walk along the wall path would lay an asset out from, starting at this cell."""
        if cell not in wall_path:
            return None
        return self.spot(cell, wall_path[(wall_path.index(cell) + 1) % len(wall_path)])

    def base_at(self, spot: WallSpot, w: int, h: int) -> Cell:
        """Where a (w, h) footprint starts when laid against the wall from a spot."""
        sx, sy = spot.start_cell
        dx, dy = spot.along_dir
        if spot.wall == "top":
            return (sx if dx >= 0 else sx - (w - 1), self.y_min)
        if spot.wall == "bottom":
            return (sx if dx >= 0 else sx - (w - 1), self.y_max - (h - 1))
        if spot.wall == "left":
            return (self.x_min, sy if dy >= 0 else sy - (h - 1))
        return (self.x_max - (w - 1), sy if dy >= 0 else sy - (h - 1))

    def wall_of(self, footprint: frozenset[Cell]) -> str | None:
        """Which wall of the room a footprint stands against, if any."""
        xs = [x for x, _ in footprint]
        ys = [y for _, y in footprint]
        if min(ys) == self.y_min:
            return "top"
        if max(ys) == self.y_max:
            return "bottom"
        if min(xs) == self.x_min:
            return "left"
        if max(xs) == self.x_max:
            return "right"
        return None


def box(base: Cell, size: tuple[int, int]) -> set[Cell]:
    """The cells of a (w, h) rectangle starting at base."""
    return {(base[0] + dx, base[1] + dy) for dx in range(size[0]) for dy in range(size[1])}


def orient_footprint_for_wall(w: int, h: int, wall: str, wall_side: str | None) -> tuple[int, int] | None:
    """The rotation of (w, h) whose side along the wall is the requested one; long by default."""
    wanted = max(w, h) if (wall_side or "long") == "long" else min(w, h)
    for cw, ch in ((w, h), (h, w)):
        if (cw if wall in {"top", "bottom"} else ch) == wanted:
            return (cw, ch)
    return None


def front_line(wall: str, base: Cell, size: tuple[int, int]) -> tuple[list[Cell], Cell]:
    """The row of cells a footprint against a wall faces, and the step deeper into the room."""
    (x0, y0), (w, h) = base, size
    if wall == "top":
        return ([(x, y0 + h) for x in range(x0, x0 + w)], (0, 1))
    if wall == "bottom":
        return ([(x, y0 - 1) for x in range(x0, x0 + w)], (0, -1))
    if wall == "left":
        return ([(x0 + w, y) for y in range(y0, y0 + h)], (1, 0))
    return ([(x0 - 1, y) for y in range(y0, y0 + h)], (-1, 0))


def plots(state: HouseWorld) -> list[Plot]:
    """Every room of the scene as a plot, by title."""
    return sorted((Plot(*room.bounds, room.title, room.id, room.entity.name) for room in state.house.rooms), key=lambda plot: plot.title)
