"""The obstacle grid: cells that stop agents or sight, and the cells a shape covers before a pose."""

from __future__ import annotations

from livinggrid.core.space import STEPS, Cell, Grid, Pose


class ObstacleGrid(Grid):
    """A grid whose objects may be solid, stopping agents, or opaque, stopping sight.

    It indexes what may stop agents or sight on each cell, as placed; whether an object stops them now it asks `passes`,
    which the state answers from its predicates: an open door lets both through.
    """

    def __init__(self, width: int, height: int) -> None:
        super().__init__(width, height)
        # The object on each cell that may be solid or opaque; None where the cell is built structure.
        self._solid: dict[Cell, int | None] = {}
        self._opaque: dict[Cell, int | None] = {}

    def passes(self, entity_id: int) -> bool:
        """Whether an object that may stop agents and sight lets them through now; the state answers this."""
        return False

    def _stops(self, index: dict[Cell, int | None], location: Cell) -> bool:
        return location in index and (index[location] is None or not self.passes(index[location]))

    def place(self, entity_id: int, pose: Pose, locations: set[Cell] | None = None, solid: bool = False, opaque: bool = False) -> None:
        clash = [cell for cell in locations or {pose.location} if solid and cell in self._solid]
        if clash:
            raise ValueError(f"Two solid things on cell={clash[0]}")
        super().place(entity_id, pose, locations)
        for index, stops in ((self._solid, solid), (self._opaque, opaque)):
            if stops:
                index.update(dict.fromkeys(self.locations(entity_id), entity_id))

    def lift(self, entity_id: int) -> None:
        for index in (self._solid, self._opaque):
            for cell in self.locations(entity_id):
                if index.get(cell) == entity_id:
                    del index[cell]
        super().lift(entity_id)

    def build(self, cells: set[Cell]) -> None:
        """Make cells solid and opaque for good: structure that no object stands for."""
        for cell in cells:
            self._solid[cell] = self._opaque[cell] = None

    def blocker(self, location: Cell) -> int | None:
        """The solid object on a cell, if any; built structure is no object."""
        return self._solid[location] if self._stops(self._solid, location) else None

    def solid_cells(self) -> set[Cell]:
        """Every cell something solid stands on."""
        return {cell for cell in self._solid if self._stops(self._solid, cell)}

    def is_free(self, location: Cell) -> bool:
        """Whether an agent may stand on a cell: inside the grid, nothing solid there."""
        return self.contains(location) and not self._stops(self._solid, location)

    def zone(self, pose: Pose, shape: tuple[Cell, ...]) -> list[Cell]:
        """The cells a shape of (ahead, aside) offsets covers before a pose; nothing past an opaque cell is in it."""
        cells = []
        for (ahead, aside), cell in zip(shape, _laid(pose, shape)):
            between = _laid(pose, tuple((nearer, aside) for nearer in range(1, ahead)))
            if self.contains(cell) and not any(self._stops(self._opaque, passed) for passed in between):
                cells.append(cell)
        return cells

    def sight(self, pose: Pose, shape: tuple[Cell, ...]) -> list[Cell]:
        """The cells of a shape laid before a pose that a straight line from the pose reaches with nothing opaque between."""
        origin = pose.location
        return [cell for cell in _laid(pose, shape) if self.contains(cell) and not any(self._stops(self._opaque, passed) for passed in _between(origin, cell))]

    def reaching(self, cells: set[Cell], shape: tuple[Cell, ...]) -> list[Pose]:
        """The poses on free cells near enough that a shape laid before them may cover one of these cells."""
        span = max(max(abs(ahead), abs(aside)) for ahead, aside in shape)
        near = {(x + dx, y + dy) for x, y in cells for dx in range(-span, span + 1) for dy in range(-span, span + 1)}
        return [pose for stand in near if self.is_free(stand) for pose in self.poses(stand)]


def _laid(pose: Pose, offsets: tuple[Cell, ...]) -> list[Cell]:
    """The cells a shape covers when laid before a pose: each offset is (ahead, aside)."""
    (x, y), ahead = pose.location, STEPS[pose.facing]
    aside = (0, 1) if ahead[1] == 0 else (1, 0)
    return [(x + ahead[0] * a + aside[0] * s, y + ahead[1] * a + aside[1] * s) for a, s in offsets]


def _between(start: Cell, end: Cell) -> list[Cell]:
    """The cells a straight line from one cell to another passes, both ends left out."""
    if start == end:
        return []
    (x, y), (x1, y1) = start, end
    dx, dy = abs(x1 - x), -abs(y1 - y)
    sx, sy = (1 if x1 > x else -1), (1 if y1 > y else -1)
    error = dx + dy
    cells = []
    while True:
        twice = 2 * error
        if twice >= dy:
            error += dy
            x += sx
        if twice <= dx:
            error += dx
            y += sy
        if (x, y) == end:
            return cells
        cells.append((x, y))
