"""Sitting down to whatever has been served on the table.

Eating is the same act at every hour, so the meal routines are this episode with a
different clock. Nothing is staged: the portion was cooked hours after the scene
was built, so this arms on the world and on whoever is free and hungry.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.graph import ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.clock import SECONDS_PER_TICK
from livinggrid.household.transitions.liquids import LOOSE

from livinggrid.living.episode import Episode, Priority, window_reservation
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Scenario
from livinggrid.living.queries import (
    DINING_SURFACE,
    DINING_TABLE_PROP,
    eatable,
    nearest_reaching_stations,
    still_cooking,
    waiting_food,
)

# The three sittings, written down once: serving works to the same clock as
# eating, and a portion laid outside a meal window is a portion nobody comes to.
# Ninety minutes of eating fits in each: the sitting itself is a quarter of an
# hour, and the widest round measured in the big house had the last of four
# residents sit down forty-five minutes after the first. They used to be hours
# wide so a meal could still land after colliding with whatever else was on;
# priorities hold the hour now, so the rest of the day is free.
BREAKFAST_WINDOW = (time(7, 30), time(9))
LUNCH_WINDOW = (time(12), time(14))
DINNER_WINDOW = (time(18, 30), time(20, 30))
MEAL_WINDOWS = (BREAKFAST_WINDOW, LUNCH_WINDOW, DINNER_WINDOW)
MIN_MEAL_EATING_TICKS = 10 * 60 // SECONDS_PER_TICK


def plated_food(state: HouseWorld, plate_id: int) -> list[int]:
    """Everything on this plate somebody could still eat."""
    return sorted(
        item_id
        for part_id in state.children.get(plate_id, ())
        for item_id in state.children.get(part_id, ())
        if eatable(state, item_id)
    )


def plates_on(state: HouseWorld, table_id: int) -> list[int]:
    """Every plate standing on this table, whoever it belongs to."""
    return sorted(
        dish_id
        for part_id in state.children.get(table_id, ())
        if kind(part := state.entities.get(part_id)) == PART
        and DINING_SURFACE.has(part)
        for dish_id in state.children.get(part_id, ())
        if kind(dish := state.entities.get(dish_id)) == ITEM and dish.name == "plate"
    )


def taken_settings(state: HouseWorld, table_id: int) -> list[int]:
    """Place settings that already belong to somebody.

    A plate with a portion on it is whoever is coming to eat it, and the dirty
    one beside it is whoever has just finished — laying a second portion by
    either would feed one person twice and another none. A clean empty plate is
    nobody's: the benchmark lays this table for four in a house of one, and
    counting those as taken stops the kitchen for good.
    """
    return [
        plate_id
        for plate_id in plates_on(state, table_id)
        if plated_food(state, plate_id)
        or DIRTY.has(state.entities[plate_id])
    ]


def laid_plates(state: HouseWorld, table_id: int) -> list[int]:
    """Every plate on this table with a meal still on it.

    A portion is a laid plate rather than a piece of food, because a helping is
    several pieces: a plate of roast is eight wedges and a piece of meat, and
    counting pieces would sit the household down to dinner eight times over.
    The crockery is what says a meal was served, too — a plate is laid, whereas
    the fruit bowl a household keeps out is not somebody's breakfast. Cereal in
    a bowl would need a mark of its own on the food.
    """
    return [plate_id for plate_id in plates_on(state, table_id) if plated_food(state, plate_id)]


class MealScenario(Scenario):
    """One person eating one served portion. Subclasses supply name and text."""

    scenes = ("home",)
    actors = (Actor((PRESENT,)),)
    repeats = -1
    # One sitting per person per day. The gap is per actor, so a household eats
    # together and nobody comes back for a second helping once their plate has
    # been cleared and the table laid again for somebody else.
    gaps = (20 * 3_600,)
    props = (DINING_TABLE_PROP,)


class MealEpisode(Episode):
    """Subclasses supply only `name` and `WINDOW`."""

    WINDOW: ClassVar[tuple[time, time]] = BREAKFAST_WINDOW
    # A sitting has a deadline the way a school run does: the window shuts and
    # the portion somebody cooked is wasted. In a household of one the benchmark
    # refills the body's diary the instant its cooldown expires, so a meal that
    # merely queues with everything else never gets to the table at all.
    priority = Priority.BODY
    # A mouthful is ninety seconds and a plate is a helping of several pieces,
    # so a dinner plate of roast is a quarter of an hour of eating before
    # anybody has walked to the table or sat down at it.
    timeout = 2_400

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._plate = None
        self._seat: int | None = None

    def ready(self, state: HouseWorld) -> bool:
        # Nothing on the table, nothing to eat: the routine waits for the cook
        # rather than arming on an empty table.
        return super().ready(state) and bool(laid_plates(state, self._prop("table")))

    def reservation_window(self, state: HouseWorld) -> tuple[int, int] | None:
        """Hold the sitting, but only while one is still on its way.

        A window held for a meal nobody can be served is dead air: the
        household has nothing to do in it and the benchmark is kept out of it.
        So it takes a plate already laid, food waiting to be served, or
        something still on the heat. The reservation moves to tomorrow the
        moment today's meal is eaten.
        """
        if not (
            laid_plates(state, self._prop("table"))
            or waiting_food(state)
            or still_cooking(state)
        ):
            return None
        return window_reservation(state, self.WINDOW)

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        plates = laid_plates(state, self._prop("table"))
        self._plate = plates[0] if plates else None
        seats = nearest_reaching_stations(state, self._prop("table"), count=1)
        self._seat = seats[0] if seats else None

    def _minimum_eating_done(self, state: HouseWorld) -> bool:
        """Whether a sitting has lasted its minimum since the first mouthful."""
        started = self.first("eating")
        return started is not None and state.tick - started >= MIN_MEAL_EATING_TICKS

    def _mouthful(self, state: HouseWorld) -> int | None:
        """The next thing to eat: what is in hand first, then what is on the plate.

        A piece already lifted off the plate is no longer on it, so a helping
        read from the plate alone would have the eater reach for the next piece
        with the last one still in their fist.
        """
        held = next(
            (
                item_id
                for item_id in state.agent(self._agent_id).held
                if eatable(state, item_id)
            ),
            None,
        )
        if held is not None:
            return held
        return next(iter(plated_food(state, self._plate)), None)

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._agent_id]
        return (
            self._mouthful(state) is None
            and self._minimum_eating_done(state)
            and agent is not None
            and not OCCUPIES.has(agent)
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        portion = self._mouthful(state)
        if portion is None:
            if not self._minimum_eating_done(state):
                return Action("wait")
            if OCCUPIES.has(agent):
                return Intent("vacate")
            return None
        # Seated first, and from a seat that reaches the table: the rest of the
        # plate is eaten without getting up, and getting up would clear the
        # occupation and start the walk over again.
        if self._seat is not None and not OCCUPIES.has(agent):
            return Intent("occupy", target=self._seat)
        # Rice is eaten off the plate, not out of the hand: a substance is
        # never picked up, and `Eat` accepts anything within reach anyway. A
        # fried egg and a slice of toast are still carried.
        if not self._loose(state, portion) and portion not in state.agent(agent_id).held:
            return Intent("pickup", target=portion)
        return Intent("eat", target=portion)

    def _loose(self, state: HouseWorld, portion_id: int) -> bool:
        portion = state.entities.get(portion_id)
        return kind(portion) == ITEM and LOOSE.has(portion)

