"""The grid: a rectangle of square cells and four facings."""

from __future__ import annotations

from collections.abc import Callable

from .base import BaseSpace, Pose

Cell = tuple[int, int]

# The step each facing takes: 0..3 are right, down, left, up.
STEPS: tuple[Cell, ...] = ((1, 0), (0, 1), (-1, 0), (0, -1))


class Grid(BaseSpace):
    """Cells of a rectangle; an entity covers one or many of them."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self._poses: dict[int, Pose] = {}
        self._cells: dict[int, frozenset[Cell]] = {}
        self._at: dict[Cell, list[int]] = {}

    # --- entities

    def place(self, entity_id: int, pose: Pose, locations: set[Cell] | None = None) -> None:
        cells = frozenset(locations) if locations is not None else frozenset({pose.location})
        self._poses[entity_id] = pose
        self._cells[entity_id] = cells
        for cell in cells:
            self._at.setdefault(cell, []).append(entity_id)

    def lift(self, entity_id: int) -> None:
        self._poses.pop(entity_id, None)
        for cell in self._cells.pop(entity_id, ()):
            self._at[cell].remove(entity_id)

    def move(self, entity_id: int, pose: Pose) -> None:
        if pose.location == self._poses[entity_id].location:
            self._poses[entity_id] = pose
            return
        self.lift(entity_id)
        self.place(entity_id, pose)

    def pose(self, entity_id: int) -> Pose | None:
        return self._poses.get(entity_id)

    def locations(self, entity_id: int) -> frozenset[Cell]:
        return self._cells.get(entity_id, frozenset())

    def entities_at(self, location: Cell) -> list[int]:
        return list(self._at.get(location, ()))

    # --- geometry

    def contains(self, location: Cell) -> bool:
        return 0 <= location[0] < self.width and 0 <= location[1] < self.height

    def neighbours(self, location: Cell) -> list[Cell]:
        x, y = location
        return [(x + dx, y + dy) for dx, dy in STEPS]

    def around(self, location: Cell) -> list[Cell]:
        x, y = location
        return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]

    def distance_to(self, goals: set[Cell]) -> Callable[[Cell], int]:
        """Manhattan distance to the nearest goal cell; a distance transform when the goals are many."""
        if len(goals) <= 32:
            return lambda cell: min(abs(cell[0] - gx) + abs(cell[1] - gy) for gx, gy in goals)
        width, height = self.width, self.height
        distance = [[width + height] * width for _ in range(height)]
        for gx, gy in goals:
            distance[gy][gx] = 0
        for y in range(height):
            for x in range(width):
                if x:
                    distance[y][x] = min(distance[y][x], distance[y][x - 1] + 1)
                if y:
                    distance[y][x] = min(distance[y][x], distance[y - 1][x] + 1)
        for y in range(height - 1, -1, -1):
            for x in range(width - 1, -1, -1):
                if x + 1 < width:
                    distance[y][x] = min(distance[y][x], distance[y][x + 1] + 1)
                if y + 1 < height:
                    distance[y][x] = min(distance[y][x], distance[y + 1][x] + 1)
        return lambda cell: distance[cell[1]][cell[0]]

    def poses(self, location: Cell) -> list[Pose]:
        return [Pose(location, facing) for facing in range(4)]

    def moves(self, pose: Pose) -> dict[str, Pose]:
        (x, y), facing = pose
        step = STEPS[facing]
        return {
            "turn_left": Pose(pose.location, (facing - 1) % 4),
            "turn_right": Pose(pose.location, (facing + 1) % 4),
            "move_forward": Pose((x + step[0], y + step[1]), facing),
        }
