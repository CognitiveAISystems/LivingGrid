"""Shared finite-state workflow for staged leisure activities."""

from __future__ import annotations

from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.graph import ITEM, kind
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.queries import item_at_asset, nearest_reaching_stations


class StagedActivityEpisode(Episode):
    """Stage a reusable kit, perform its activity, then restore the kit."""

    # A pastime: what somebody does with an hour nothing else is claiming.
    priority = Priority.IDLE
    ACTIVITY: ClassVar[str] = ""
    ITEM_KEYS: ClassVar[tuple[str, ...]] = ()
    ACTIVITY_ITEM: ClassVar[str] = ""
    SEAT_TYPE: ClassVar[str | None] = None
    timeout = 2_400

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._work_part = None
        self._seat: int | None = None
        self._items: dict[str, int] = {}
        self._home: dict[str, int] = {}

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        if not self.ACTIVITY or self.ACTIVITY_ITEM not in self.ITEM_KEYS:
            raise RuntimeError(f"{self.name} has an invalid staged activity definition")
        self._work_part = self._prop("work-part")
        self._seat = self._find_seat(state)
        self._items = {key: self._prop(key) for key in self.ITEM_KEYS}
        self._home = {key: self._home_part(key) for key in self.ITEM_KEYS}

    @property
    def required_stations(self) -> set[int]:
        """The part this kit is laid out on.

        Read off the declaration rather than the latched field: the scheduler
        asks before the episode starts, which is the only moment refusing it
        still prevents two bodies being sent to one sofa.
        """
        bound = self.ctx.props.get("work-part") or ()
        return {bound[0]} if bound else set()

    def _find_seat(self, state: HouseWorld) -> int | None:
        if self.SEAT_TYPE is None:
            return self._work_part
        seats = nearest_reaching_stations(
            state,
            self._work_part,
            count=1,
            asset_type=self.SEAT_TYPE,
        )
        # A remote chair is worse than no chair: walking from it to the target
        # clears occupation and makes the routine loop. Standing work remains
        # executable when generation did not place a station within reach.
        return seats[0] if seats else None

    def _item(self, state: HouseWorld, key: str) -> Entity:
        item = state.entities.get(self._items[key])
        if kind(item) != ITEM:
            raise RuntimeError(f"{self.name} item {key!r} disappeared")
        return item

    def _packed_up(self, state: HouseWorld) -> bool:
        return all(state.parent(self._item(state, key).id) == self._home[key] for key in self.ITEM_KEYS)

    def _activity_running(self, state: HouseWorld) -> bool:
        running = state.agent(self._agent_id).progress
        return running is not None and running.name == self.ACTIVITY

    def done(self, state: HouseWorld) -> bool:
        return self.did(self.ACTIVITY) and self._packed_up(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        finished = self.did(self.ACTIVITY)
        if finished and self._packed_up(state):
            return None

        hands = state.agent(agent_id).held
        for key, item_id in self._items.items():
            self._item(state, key)
            if item_id in hands:
                target = self._home[key] if finished else self._work_part
                return Intent("place", target=target)

        if not finished:
            for key, item_id in self._items.items():
                self._item(state, key)
                if not item_at_asset(state, item_id, self._work_part):
                    return Intent("pickup", target=item_id)
            if self._activity_running(state):
                return Action("wait")
            if self._seat is not None and not OCCUPIES.has(agent):
                return Intent("occupy", target=self._seat)
            return Intent("use", target=self._items[self.ACTIVITY_ITEM])

        if OCCUPIES.has(agent):
            return Intent("vacate")
        for key, item_id in self._items.items():
            if state.parent(self._item(state, key).id) != self._home[key]:
                return Intent("pickup", target=item_id)
        return None

