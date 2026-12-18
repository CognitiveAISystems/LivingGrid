"""A house drawn by hand: its rooms' floors, its doorways and its furniture, laid out and furnished as drawn."""

from __future__ import annotations

import pickle
import random
from dataclasses import dataclass, field
from pathlib import Path

from livinggrid.core.space import Cell
from livinggrid.generation.base import AssetCounts, Furnisher, Layout
from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.graph import ASSET
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import WALL_MOUNTED
from livinggrid.household.model.space import HouseGrid

# A piece of furniture: its type, anchor, footprint, facing and properties.
DrawnAsset = tuple[str, Cell, frozenset[Cell], int, tuple[str, ...]]


@dataclass
class DrawnHouse(Layout, Furnisher):
    """Floors by room title, doorway cells with whether a door hangs there, and the furniture; `Generator(house, house)` builds it."""

    width: int
    height: int
    rooms: dict[str, set[Cell]] = field(default_factory=dict)
    doorways: dict[Cell, bool] = field(default_factory=dict)
    assets: list[DrawnAsset] = field(default_factory=list)

    def lay_out(self, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> HouseGrid:
        grid = HouseGrid(self.width, self.height)
        for number, title in enumerate(sorted(config.rooms), 1):
            grid.add_room(number, self.rooms[title])
        for cells, door in self.doorway_groups():
            grid.add_doorway(cells, door)
        grid.raise_walls()
        return grid

    def furnish(self, state: HouseWorld, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> None:
        for asset_type, anchor, cells, facing, properties in self.assets:
            state.add_asset(asset_type, anchor, set(cells), properties, facing)

    def doorway_groups(self) -> list[tuple[set[Cell], bool]]:
        """The doorway cells joined side by side into doorways, each with its door flag."""
        groups: list[tuple[set[Cell], bool]] = []
        left = set(self.doorways)
        while left:
            start = min(left)
            group, frontier = {start}, [start]
            while frontier:
                x, y = frontier.pop()
                for side in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if side in left and side not in group:
                        group.add(side)
                        frontier.append(side)
            left -= group
            groups.append((group, self.doorways[start]))
        return groups

    @staticmethod
    def of(state: HouseWorld) -> DrawnHouse:
        """A built house as drawn: a generated one to start editing from."""
        grid = state.space
        assets = [
            (asset.name, grid.pose(asset.id).location, frozenset(grid.locations(asset.id)), grid.pose(asset.id).facing, (str(WALL_MOUNTED),) if WALL_MOUNTED.has(asset) else ())
            for asset in state.of(ASSET)
            if asset.name != "door"
        ]
        return DrawnHouse(
            grid.width,
            grid.height,
            {room.title: set(room.cells) for room in state.house.rooms},
            {cell: doorway.door for doorway in grid.doorways() for cell in doorway.cells},
            assets,
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_bytes(pickle.dumps(self))

    @staticmethod
    def load(path: str | Path) -> DrawnHouse:
        return pickle.loads(Path(path).read_bytes())
