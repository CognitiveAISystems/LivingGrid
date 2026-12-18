"""The house's clock: its time moves on with every tick."""

from __future__ import annotations

from livinggrid.core.world import Transition
from ..model.places import TIME
from ..model.graph import OUTDOORS
from ..model.house import HouseWorld

CLOCK = "clock"
SECONDS_PER_TICK = 1


class Clock(Transition):
    """The outdoors' `time` moves on by the seconds a tick lasts."""

    name = CLOCK

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(env.id,) for env in state.of(OUTDOORS)]

    def precondition(self, state: HouseWorld, env_id: int) -> bool:
        return True

    def effect(self, state: HouseWorld, env_id: int) -> None:
        TIME.set(state.entities[env_id], TIME.of(state.entities[env_id]) + SECONDS_PER_TICK)
