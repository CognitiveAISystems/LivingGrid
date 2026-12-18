"""Clearing up: dirty dishes into the dishwasher, and the machine run when due.

Deliberately ignorant of which meal made the mess. It arms on dirty crockery
standing anywhere the household eats, so breakfast, lunch and dinner are all
served by this one routine rather than each growing a cleanup episode of its
own. The machine is loaded every time, and started when it holds a load worth
a cycle or the day is over — which is when a person runs theirs.
"""

from __future__ import annotations

from datetime import time

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LOCKED
from livinggrid.household.transitions.cleaning import DIRTY, WASHABLE
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .meal import MEAL_WINDOWS
from livinggrid.living.queries import COOKWARE, CROCKERY_ROOMS, WASHING_UP_ROOMS, holds_food, room_type, standing_on

# What a machine holds, not what a household eats off: a threshold per resident
# makes a one-person house run a three-plate cycle and a four-person house never
# reach twelve, because not everybody is home for every meal.
FULL_LOAD = 8
# When a part-load goes on anyway. Nobody leaves a day's washing up standing
# overnight because the drum was half empty. An office is empty by then, so
# there the load alone decides — which it always reaches, because the tea
# breaks stop when the last clean mug does.
EVENING_RUN = time(21)


def dirty_dishes(state: HouseWorld, machine_id: int) -> list[int]:
    """Washable crockery waiting in the kitchen, dirty, finished with and loose.

    A plate is soiled the moment the meal is served on it, so emptiness is
    what separates a plate to clear from somebody's breakfast: without it the
    table would be cleared out from under the person about to eat. Cookware is
    `wash_up`'s, and what is already in the machine is loaded, not waiting.
    """
    return sorted(
        item_id
        for item_id, item in state.entities.items()
        if kind(item) == ITEM
        and WASHABLE.has(item)
        and item.name not in COOKWARE
        and DIRTY.has(item)
        and not holds_food(state, item_id)
        and standing_on(state, item_id) not in (None, machine_id)
        and room_type(state, item_id) in CROCKERY_ROOMS
    )


class ClearTableEpisode(Episode):
    name = "clear_table"
    # No window of its own: a table is cleared between sittings, see ready().
    # Was 600 for the table alone; the sweep now covers the whole kitchen and a
    # day's mugs with it, so the walk is longer. Declaring more costs arming —
    # the scheduler refuses a routine whose whole timeout would run into a
    # reserved benchmark episode — so tighten this back to what a rebuild
    # measures for `ticks_used`.
    timeout = 1_200
    # The second half of the sitting rather than housekeeping: while the last
    # plate stands there is nowhere to lay the next meal, so the whole chain
    # waits on this. Below the benchmark it waited thirty-three hours.
    priority = Priority.BODY

    def ready(self, state: HouseWorld) -> bool:
        # The table is cleared once the sitting is over, never during it: a
        # place setting is what tells the server everybody has been fed, so
        # lifting one mid-meal frees a place they lay a second portion in.
        # A machine already mid-cycle locks its door, so arming against it
        # would send somebody to stand at a dishwasher they cannot open.
        return (
            super().ready(state)
            and not any(state.outdoors.within(window) for window in MEAL_WINDOWS)
            and not LOCKED.has(state.object(self._dishwasher(state).id).bearer(LOCKED))
            and bool(self._waiting(state) or self._worth_starting(state))
        )

    def _dishwasher(self, state: HouseWorld) -> Entity:
        entity = state.entities.get(self._prop("dishwasher"))
        if kind(entity) != ASSET:
            raise RuntimeError("clear_table required dishwasher is missing")
        return entity

    def _waiting(self, state: HouseWorld) -> list[int]:
        return dirty_dishes(state, self._prop("dishwasher"))

    def _running(self, state: HouseWorld) -> bool:
        """Whether this run actually started a wash, not merely found one."""
        machine_id = self._prop("dishwasher")
        return any(event.name == "dishwasher_start" and event.args == (machine_id,) for event in self.trace)

    def _load(self, state: HouseWorld) -> int:
        """How much dirty crockery is waiting inside the machine."""
        machine_id = self._prop("dishwasher")
        return sum(
            1
            for part_id in state.children.get(machine_id, ())
            for item in state.kids(part_id, ITEM)
            if DIRTY.has(item)
        )

    def _worth_starting(self, state: HouseWorld) -> bool:
        """Whether the machine as it stands is worth a cycle."""
        load = self._load(state)
        return load > 0 and (load >= FULL_LOAD or state.outdoors.time.time() >= EVENING_RUN)

    def done(self, state: HouseWorld) -> bool:
        return (
            not self._waiting(state)
            and not state.agent(self._agent_id).held
            and state.object(self._dishwasher(state).id).closed
            and (self._running(state) or not self._worth_starting(state))
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        machine_id = self._prop("dishwasher")
        machine = self._dishwasher(state)
        hands = state.agent(agent_id).held
        remaining = self._waiting(state)

        if remaining or hands:
            dish = hands[0] if hands else remaining[0]
            if dish not in hands:
                return Intent("pickup", target=dish)
            if not state.agent(agent_id).faces(machine_id):
                return Intent("go_to", target=machine_id)
            if state.object(machine.id).closed:
                return Intent("open", target=machine_id)
            return Action("place", target=dish, position=machine_id)

        if not state.agent(agent_id).faces(machine_id):
            return Intent("go_to", target=machine_id)
        if state.object(machine.id).is_open:
            return Intent("close", target=machine_id)
        if not POWERED.has(machine) and self._worth_starting(state):
            return Intent("turn_on", target=machine_id)
        return None


class ClearTableScenario(Scenario):
    name = "clear_table"
    description = (
        "Somebody clears the dirty plates and mugs a day leaves around the "
        "kitchen or the staffroom, loads them into the dishwasher and starts "
        "it once it holds a cycle's worth of washing up."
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
    )
    episodes = (ClearTableEpisode,)
