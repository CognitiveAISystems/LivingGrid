"""What the house does to objects by itself: soap wears off, dishes soil, a kitchen timer rings."""

from __future__ import annotations

from livinggrid.core.world import Entity, Transition
from ..model.agents import NEXT_ROOMS
from ..model.house import HouseWorld
from ..model.keys import State
from ..model.places import TIME
from ..model.graph import ITEM
from .cleaning import COATED, DIRTY, WASHABLE
from .heat import COOKED_STATES
from .food import FOOD


SOAP_LIFETIME = 10 * 60
# The house time a kitchen timer rings at.
RINGS_AT = State("rings-at")


class SoapDecay(Transition):
    """A soap coating wears off ten minutes after it was applied; other coatings stay."""

    name = "soap_decay"
    duration = SOAP_LIFETIME

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if COATED.has(item)]

    def precondition(self, state: HouseWorld, item_id: int) -> bool:
        return COATED.of(state.entities[item_id]) == "soap"

    def effect(self, state: HouseWorld, item_id: int) -> None:
        COATED.drop(state.entities[item_id])


class Soiling(Transition):
    """A clean `washable` dish turns dirty once cooked food rests on it; raw produce leaves it clean."""

    name = "soiling"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(dish.id,) for dish in state.of(ITEM) if WASHABLE.has(dish)]

    def precondition(self, state: HouseWorld, dish_id: int) -> bool:
        return not DIRTY.has(state.entities[dish_id]) and self.cooked(state, dish_id) is not None

    def effect(self, state: HouseWorld, dish_id: int) -> None:
        DIRTY.set(state.entities[dish_id])

    @staticmethod
    def cooked(state: HouseWorld, dish_id: int) -> Entity | None:
        """The cooked food resting on a dish, if any."""
        cooked = (food for food in state.object(dish_id).contents if FOOD.has(food) and any(key.has(food) for key in COOKED_STATES))
        return next(cooked, None)


class KitchenTimer(Transition):
    """A kitchen timer rings at its `rings-at` time, heard through the doorways around it."""

    name = "kitchen_timer"
    loudness = NEXT_ROOMS

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(timer.id,) for timer in state.of(ITEM) if RINGS_AT.has(timer)]

    def precondition(self, state: HouseWorld, timer_id: int) -> bool:
        return TIME.of(state.outdoors.entity) >= RINGS_AT.of(state.entities[timer_id])

    def effect(self, state: HouseWorld, timer_id: int) -> None:
        RINGS_AT.drop(state.entities[timer_id])
