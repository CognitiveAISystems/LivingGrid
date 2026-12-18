"""Office lunch: a packed meal out of the fridge, heated, eaten, cleared away.

The container is a disposable one, so it ends in the ashcan rather than the
sink; the spoon is borrowed from the kitchen and goes back where it came from.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import OPEN
from livinggrid.household.transitions.food import BURNED
from livinggrid.household.transitions.liquids import TEMPERATURE
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .meal import MIN_MEAL_EATING_TICKS
from livinggrid.living.queries import item_inside, nearest_reaching_stations, open_step, waste_part

KITCHEN_ROOMS = ("office-kitchen",)
DINING_ROOMS = ("cafeteria", "office-kitchen")
# Lunches brought in for the week. A meal is a consumable, like the pack of
# teabags in `tea_break`: the supply is staged once and the routine runs while
# it lasts. Three covers any horizon a rollout has ever reached.
LUNCH_COUNT = 3


class OfficeLunchEpisode(Episode):
    name = "office_lunch"
    WINDOW: ClassVar[tuple[time, time]] = (time(12), time(14))
    # Heating alone is two 10-minute thermal steps, and the cafeteria is a room
    # away from the kitchen the meal is fetched and binned in.
    timeout = 3_600
    # The office stops for lunch; a task set at noon waits for it.
    priority = Priority.BODY

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._container = None
        self._meal = None
        self._spoon = None
        self._spoon_home: int | None = None
        self._seat: int | None = None

    @property
    def required_stations(self) -> set[int]:
        """The microwave, which the meal occupies for its whole heating cycle."""
        return set(self.ctx.props["microwave"])

    def ready(self, state: HouseWorld) -> bool:
        # An exhausted supply must leave the routine unarmed, never send the
        # actor after a lunch that has already been eaten.
        return super().ready(state) and self._packed_lunch(state) is not None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        self._container, self._meal = self._packed_lunch(state)
        self._spoon = self._prop("spoon")
        # Read before the spoon is ever picked up: an item's parent becomes the
        # hand the moment it is, and this is where it has to go back.
        self._spoon_home = state.parent(self._spoon)
        seats = nearest_reaching_stations(state, self._prop("table"), count=1)
        self._seat = seats[0] if seats else None

    def _minimum_eating_done(self, state: HouseWorld) -> bool:
        """Whether a sitting has lasted its minimum since the first mouthful."""
        started = self.first("eating")
        return started is not None and state.tick - started >= MIN_MEAL_EATING_TICKS

    def _packed_lunch(self, state: HouseWorld) -> tuple[time, time] | None:
        """The first container still holding a meal, and that meal.

        The pass takes whichever lunch is left rather than counting passes: an
        eaten meal is gone from the world, so the supply answers for itself.
        """
        meals = set(self.ctx.props["meal"])
        for container_id in self.ctx.props["container"]:
            for part_id in state.children.get(container_id, ()):
                for child_id in state.children.get(part_id, ()):
                    if child_id in meals:
                        return container_id, child_id
        return None

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"office_lunch required asset {key!r} is missing")
        return entity

    def _inside(self, state: HouseWorld, item_id: int, asset_id: int) -> bool:
        enclosing = state.object(item_id).enclosing_asset
        return enclosing is not None and enclosing[0].id == asset_id

    def _hot(self, state: HouseWorld) -> bool:
        """Whether the meal is through the microwave; an eaten meal is gone."""
        meal = state.entities.get(self._meal)
        if kind(meal) != ITEM:
            return True
        return TEMPERATURE.of(meal) == "hot"

    def done(self, state: HouseWorld) -> bool:
        if (
            not self.did("eating", self._meal)
            or not self._minimum_eating_done(state)
            or not item_inside(state, self._container, self._prop("bin"))
        ):
            return False
        return self._spoon_home is None or state.parent(self._spoon) == self._spoon_home

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        hands = state.agent(agent_id).held
        if self.did("eating", self._meal):
            if not self._minimum_eating_done(state):
                return Action("wait")
            return self._clear_away(state, agent, hands)
        return self._meal_step(state, agent_id, hands)

    def _meal_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        agent = state.agent(agent_id)
        fridge_id = self._prop("fridge")
        microwave_id = self._prop("microwave")
        table_id = self._prop("table")
        fridge = self._asset(state, "fridge")
        microwave = self._asset(state, "microwave")
        container = state.entities.get(self._container)
        if kind(container) != ITEM:
            raise RuntimeError("office_lunch container disappeared before the meal")

        if self._inside(state, self._container, fridge_id):
            if state.object(fridge.id).closed:
                if not agent.faces(fridge_id):
                    return Intent("go_to", target=fridge_id)
                return Intent("open", target=fridge_id)
            return Intent("pickup", target=self._container)

        if self._container in hands and not self._hot(state):
            if state.object(fridge.id).is_open and agent.faces(fridge_id):
                return Intent("close", target=fridge_id)
            if not agent.faces(microwave_id):
                return Intent("go_to", target=microwave_id)
            if state.object(microwave.id).closed:
                return Intent("open", target=microwave_id)
            return Action(
                "place",
                target=self._container,
                position=microwave_id,
            )

        if self._inside(state, self._container, microwave_id):
            if self._hot(state):
                if POWERED.has(microwave):
                    return Intent("turn_off", target=microwave_id)
                if state.object(microwave.id).closed:
                    return Intent("open", target=microwave_id)
                return Intent("pickup", target=self._container)
            # The lid comes off before the door shuts, which is also what makes
            # the meal reachable to eat later.
            if state.object(container.id).closed:
                return Intent("open", target=self._container)
            if state.object(microwave.id).is_open:
                return Intent("close", target=microwave_id)
            if not POWERED.has(microwave):
                return Intent("turn_on", target=microwave_id)
            return Action("wait")

        if self._container in hands:
            if state.object(microwave.id).is_open and agent.faces(microwave_id):
                return Intent("close", target=microwave_id)
            if not agent.faces(table_id):
                return Intent("go_to", target=table_id)
            return Action(
                "place",
                target=self._container,
                position=table_id,
            )

        return self._eat_step(state, agent_id, hands)

    def _eat_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        if self._spoon not in hands:
            step = open_step(state, self._spoon_home)
            if step is not None:
                return step
            return Intent("pickup", target=self._spoon)
        if self._meal not in hands:
            return Intent("pickup", target=self._meal)
        agent = state.entities[agent_id]
        if agent is not None and not OCCUPIES.has(agent):
            if self._seat is not None:
                return Intent("occupy", target=self._seat)
        return Intent("eat", target=self._meal)

    def _clear_away(self, state: HouseWorld, agent, hands: list[int]) -> Action | Intent | None:
        """Bin the container, then put the spoon back where it was found."""
        bin_id = self._prop("bin")
        ashcan = self._asset(state, "bin")

        if OCCUPIES.has(agent):
            return Intent("vacate")

        if not item_inside(state, self._container, bin_id):
            if self._container not in hands:
                return Intent("pickup", target=self._container)
            if not state.agent(agent.id).faces(bin_id):
                return Intent("go_to", target=bin_id)
            if state.object(ashcan.id).closed:
                return Intent("open", target=bin_id)
            return Action(
                "place",
                target=self._container,
                position=waste_part(state, bin_id),
            )

        if state.object(ashcan.id).is_open and state.agent(agent.id).faces(bin_id):
            return Intent("close", target=bin_id)

        if self._spoon in hands and self._spoon_home is not None:
            step = open_step(state, self._spoon_home)
            if step is not None:
                return step
            return Intent("place", target=self._spoon_home)
        return None


class OfficeLunchScenario(Scenario):
    name = "office_lunch"
    description = (
        "An employee takes a packed meal out of the office fridge, heats it in "
        "the microwave, fetches a spoon, eats at a cafeteria table, bins the "
        "empty container and puts the spoon back."
    )
    scenes = ("office",)
    actors = (Actor((PRESENT,)),)
    repeats = LUNCH_COUNT
    # One lunch a day per worker: the window is two hours wide, so the gap only
    # has to outlast it, and the spare hours keep a late sitting from arming a
    # second one before midnight.
    gaps = (20 * 3_600,)
    props = (
        Prop(
            key="fridge",
            kind="asset",
            type="fridge",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="food-container",
        ),
        Prop(
            key="microwave",
            kind="asset",
            type="microwave",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="food-container",
        ),
        Prop(
            key="table",
            kind="asset",
            type="table",
            rooms=DINING_ROOMS,
            policy="require",
            part_item_type="food-container",
        ),
        Prop(
            key="bin",
            kind="asset",
            type="ashcan",
            rooms=DINING_ROOMS,
            policy="require",
            part_item_type="food-container",
        ),
        Prop(
            key="container",
            type="food-container",
            count=LUNCH_COUNT,
            rooms=KITCHEN_ROOMS,
            assets=("fridge",),
            lacks=(OPEN,),
            owner_role=0,
            policy="always_spawn",
        ),
        # Drawn from what the container accepts and staged inside it: a lunch
        # arrives packed, it is not assembled in the office kitchen.
        Prop(
            key="meal",
            count=LUNCH_COUNT,
            stowable_in="container",
            lacks=(BURNED,),
            states={TEMPERATURE: "cold"},
            owner_role=0,
        ),
        Prop(
            key="spoon",
            type="spoon",
            rooms=KITCHEN_ROOMS,
            assets=("countertop", "sideboard"),
            inside=None,
        ),
    )
    episodes = (OfficeLunchEpisode,)
