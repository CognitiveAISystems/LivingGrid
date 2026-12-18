"""Emptying the dishwasher: clean crockery goes back in the cupboard.

Arms on a finished machine, keeping plates in circulation instead of letting them
live in the dishwasher. Only what the given cupboard will take is put back; a pan
belonging on another shelf stays where it is rather than starting a search.
"""

from __future__ import annotations

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LOCKED
from livinggrid.household.transitions.cleaning import DIRTY, WASHABLE

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import WASHING_UP_ROOMS, open_step


def cupboard_part(state: HouseWorld, cupboard_id: int, item_type: str) -> int | None:
    """The shelf in this cupboard that takes such a thing, if it has one."""
    return next(
        (
            part_id
            for part_id in state.children.get(cupboard_id, ())
            if kind(state.entities.get(part_id)) == PART
            and state.part(part_id).accepts(item_type)
        ),
        None,
    )


def washed_up(state: HouseWorld, machine_id: int, cupboard_id: int) -> list[int]:
    """Clean crockery in the machine that this cupboard would take back."""
    return sorted(
        item.id
        for part_id in state.children.get(machine_id, ())
        for item in state.kids(part_id, ITEM)
        if WASHABLE.has(item)
        and not DIRTY.has(item)
        and cupboard_part(state, cupboard_id, item.name) is not None
    )


class PutAwayDishesEpisode(Episode):
    name = "put_away_dishes"
    # No window: the machine finishes when it finishes.
    timeout = 1_800
    priority = Priority.CHORE

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"put_away_dishes required asset {key!r} is missing")
        return entity

    def _washed_up(self, state: HouseWorld) -> list[int]:
        return washed_up(state, self._prop("dishwasher"), self._prop("cupboard"))

    def ready(self, state: HouseWorld) -> bool:
        # A machine mid-cycle locks its door, so arming against it would send
        # somebody to stand at a dishwasher they cannot open.
        return (
            super().ready(state)
            and not LOCKED.has(state.object(self._asset(state, "dishwasher").id).bearer(LOCKED))
            and bool(self._washed_up(state))
        )

    def done(self, state: HouseWorld) -> bool:
        machine = self._asset(state, "dishwasher")
        hands = state.agent(self._agent_id).held
        # Somebody has loaded the table's dirty plates in and started a wash
        # while this was under way. The door is locked, what is still inside is
        # being washed again, and there is nothing left to do but carry off
        # what is already in hand — the routine arms again when the cycle ends.
        if LOCKED.has(state.object(machine.id).bearer(LOCKED)):
            return not hands
        return not self._washed_up(state) and state.object(machine.id).closed and not hands

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        machine_id, cupboard_id = self._prop("dishwasher"), self._prop("cupboard")
        hands = state.agent(agent_id).held
        remaining = self._washed_up(state)

        if remaining or hands:
            dish = hands[0] if hands else remaining[0]
            if dish not in hands:
                if not state.agent(agent_id).faces(machine_id):
                    return Intent("go_to", target=machine_id)
                if state.object(self._asset(state, "dishwasher").id).closed:
                    return Intent("open", target=machine_id)
                return Intent("pickup", target=dish)
            item = state.entities.get(dish)
            shelf = cupboard_part(
                state, cupboard_id, item.name if kind(item) == ITEM else ""
            )
            if not state.agent(agent_id).faces(cupboard_id):
                return Intent("go_to", target=cupboard_id)
            step = open_step(state, shelf)
            if step is not None:
                return step
            return Action("place", target=dish, position=shelf)

        for key in ("dishwasher", "cupboard"):
            if state.object(self._asset(state, key).id).is_open:
                if not state.agent(agent_id).faces(self._prop(key)):
                    return Intent("go_to", target=self._prop(key))
                return Intent("close", target=self._prop(key))
        return None


class PutAwayDishesScenario(Scenario):
    name = "put_away_dishes"
    description = (
        "Somebody empties the finished dishwasher, carrying the clean plates "
        "back to the cupboard they are kept in and shutting both doors."
    )
    scenes = ("home", "office")
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (0,)
    props = (
        Prop(
            key="dishwasher",
            kind="asset",
            type="dishwasher",
            rooms=WASHING_UP_ROOMS,
            policy="require",
            part_item_type="plate",
        ),
        Prop(
            key="cupboard",
            kind="asset",
            type="cabinet",
            rooms=WASHING_UP_ROOMS,
            policy="require",
            part_item_type="plate",
        ),
    )
    episodes = (PutAwayDishesEpisode,)
