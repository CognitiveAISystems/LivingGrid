"""Building a house: a layout walls its rooms, a furnisher stands the assets, then the house is stocked and checked."""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.places import TITLE
from livinggrid.household.model.space import HouseGrid
from .check import unreachable_assets
from .parts import populate_parts

# Per room plan name: how many assets of each type it holds.
AssetCounts = dict[str, dict[str, int]]


class SceneGenerationError(RuntimeError):
    """A seed-dependent generation failure that may succeed after reseeding.

    Invalid configuration and programming errors keep their own exception types; callers retry on this one alone.
    """


class Layout(ABC):
    """Lays out the floor: the rooms, numbered from 1 in the order of their plan names, walled with gaps for passages."""

    @abstractmethod
    def lay_out(self, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> HouseGrid: ...


class Furnisher(ABC):
    """Stands each room's assets in a laid-out house."""

    @abstractmethod
    def furnish(self, state: HouseWorld, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> None: ...


def draw_assets(config: SceneConfig, rng: random.Random) -> AssetCounts:
    """Draw every room's assets before anything is laid out, so the layout sizes a room for what it gets."""
    return {
        room_id: {
            req.asset_type: count
            for req in room_def.default_assets
            if (count := rng.randint(req.count, max(req.count, req.up_to or req.count)))
        }
        for room_id, room_def in sorted(config.rooms.items())
    }


@dataclass(frozen=True)
class Generator:
    """A house built by one layout and one furnisher."""

    layout: Layout
    furnisher: Furnisher

    def stand(self, config: SceneConfig, assets: AssetCounts, rng: random.Random, start: datetime) -> HouseWorld:
        """Lay the house out, hang its doors and furnish it."""
        state = HouseWorld(space=self.layout.lay_out(config, assets, rng), catalog=config.catalog)
        state.add_rooms([(room_def.room_type, {**dict.fromkeys(room_def.properties, True), TITLE: title}) for title, room_def in sorted(config.rooms.items())], start)
        doorways = state.space.doorways()
        entrance = next((doorway for doorway in doorways if len(doorway.rooms) == 1), None)
        for doorway in doorways:
            if doorway.door:
                state.add_asset("door", min(doorway.cells), set(doorway.cells), properties=["entrance"] if doorway == entrance else None)
        self.furnisher.furnish(state, config, assets, rng)
        return state

    def generate(self, config: SceneConfig, assets: AssetCounts, rng: random.Random, start: datetime) -> HouseWorld:
        """Stand the house, stock the baseline inventory and check every piece is reachable."""
        state = self.stand(config, assets, rng, start)
        populate_parts(state, config, rng)
        unreachable = unreachable_assets(state)
        if unreachable:
            raise SceneGenerationError(f"Nobody can reach {unreachable} in this scene")
        return state
