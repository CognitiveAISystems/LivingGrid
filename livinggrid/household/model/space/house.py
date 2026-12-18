"""The house grid: rooms, the doorways between them, and the walls round them all."""

from __future__ import annotations

from dataclasses import dataclass

from livinggrid.core.space import STEPS, Cell, Pose

from .obstacles import ObstacleGrid


@dataclass(frozen=True)
class Doorway:
    """A gap in the walls joining two rooms, or a room and the outdoors: a door hangs in it, or it stays an open span."""

    cells: frozenset[Cell]
    rooms: frozenset[int]
    door: bool


class HouseGrid(ObstacleGrid):
    """An obstacle grid laid out as a house: rooms joined by doorways, walled all round."""

    def __init__(self, width: int, height: int) -> None:
        super().__init__(width, height)
        self._rooms: list[int] = []
        self._room_at: dict[Cell, int] = {}
        self._doorways: list[Doorway] = []
        self._doorway_at: dict[Cell, Doorway] = {}
        self._walls: frozenset[Cell] = frozenset()

    def add_room(self, room_id: int, cells: set[Cell]) -> None:
        self.place(room_id, Pose(min(cells)), cells)
        self._rooms.append(room_id)
        self._room_at.update(dict.fromkeys(cells, room_id))

    def add_doorway(self, cells: set[Cell], door: bool = True) -> None:
        """Open a gap in the walls between the rooms its cells border."""
        rooms = {self._room_at[side] for cell in cells for side in self.neighbours(cell) if side in self._room_at}
        doorway = Doorway(frozenset(cells), frozenset(rooms), door)
        self._doorways.append(doorway)
        self._doorway_at.update(dict.fromkeys(cells, doorway))

    def raise_walls(self) -> None:
        """Wall every room all round, leaving its doorways as gaps."""
        ring = {(x + dx, y + dy) for x, y in self._room_at for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        self._walls = frozenset(ring - self._room_at.keys() - self._doorway_at.keys())
        self.build(self._walls)

    def room(self, location: Cell) -> int | None:
        """The room whose floor a cell is, if any."""
        return self._room_at.get(location)

    def rooms(self) -> list[int]:
        """The rooms' ids, in the order they were laid out."""
        return self._rooms

    def doorways(self) -> list[Doorway]:
        return self._doorways

    def walls(self) -> frozenset[Cell]:
        return self._walls

    def rooms_at(self, location: Cell) -> set[int]:
        """The rooms an agent on a cell shares: its own, or in a doorway both rooms it joins; a wall or the outdoors is in none."""
        if location in self._room_at:
            return {self._room_at[location]}
        doorway = self._doorway_at.get(location)
        return set(doorway.rooms) if doorway is not None else set()

    def is_passage(self, location: Cell) -> bool:
        """Whether a cell lies in a doorway."""
        return location in self._doorway_at

    @staticmethod
    def bounds(cells: frozenset[Cell]) -> tuple[int, int, int, int]:
        """The extent of a floor: x_min, y_min, x_max, y_max."""
        xs = [x for x, _ in cells]
        ys = [y for _, y in cells]
        return min(xs), min(ys), max(xs), max(ys)

    @staticmethod
    def interior(cells: frozenset[Cell]) -> set[Cell]:
        """The cells of a floor whose every neighbour, diagonals included, is floor too."""
        return {(x, y) for x, y in cells if all((x + dx, y + dy) in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1))}

    @staticmethod
    def inside(cells: frozenset[Cell], passage: Cell, depth: int) -> list[Cell]:
        """The first `depth` cells of a floor straight in from a passage cell in its wall."""
        for dx, dy in STEPS:
            line = [(passage[0] + dx * k, passage[1] + dy * k) for k in range(1, depth + 1)]
            if line[0] in cells:
                return [cell for cell in line if cell in cells]
        return []

    def standable(self, location: Cell) -> bool:
        """Whether an agent may come to rest, or an object be dropped, on a cell; never in a doorway."""
        return self.is_free(location) and not self.is_passage(location)
