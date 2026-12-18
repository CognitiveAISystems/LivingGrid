"""Heat: temperature drifting toward what surrounds an object, and the cooking it drives."""

from __future__ import annotations

from livinggrid.core.world import Entity, Transition
from ..model.house import HouseWorld
from .cleaning import COATED
from .liquids import BOILED, LIQUID, LIQUID_CONTAINER, TEMPERATURE
from .food import BURNED, CRACKABLE, CRACKED, EDIBLE, PORTIONS, SLICED
from ..model.graph import AGENT, ASSET, ITEM, PART, kind
from ..model.keys import Property, State
from .switches import POWERED


BAKEABLE = Property("bakeable")
BOILABLE = Property("boilable")
BREWABLE = Property("brewable")
BURNABLE = Property("burnable")
FRYABLE = Property("fryable")
HEATABLE = Property("heatable")
HEAT_SOURCE = Property("heat-source")
HEATS = Property("heats")
SELF_HEATING = Property("self-heating")
TOAST_APPLIANCE = Property("toast-appliance")
TOASTABLE = Property("toastable")
PORTIONABLE = Property("portionable")
BAKED = State("baked")
FRIED = State("fried")
TOASTED = State("toasted")
USED = State("used")

# Each way of cooking: what can be cooked so, and the state it sets; food is cooked once any of them holds.
COOKING = ((FRYABLE, FRIED), (TOASTABLE, TOASTED), (BAKEABLE, BAKED), (BOILABLE, BOILED))
COOKED_STATES = tuple(done for _, done in COOKING)

# How a part of cookware cooks what lies on it: inside a pot, in a pan, on a tray.
COOKS = Property("cooks")
BOIL, FRY, BAKE = "boil", "fry", "bake"
LEVELS = ("frozen", "cold", "room", "hot")
# Seconds one step between neighbouring levels takes.
STEP_SECONDS = {("frozen", "cold"): 2 * 60 * 60, ("cold", "room"): 10 * 60, ("room", "hot"): 10 * 60}


def in_lit_heater(state: HouseWorld, item: Entity) -> bool:
    """Whether an item sits on the heating part of a powered heat source that is shut if it has a lid."""
    return _lit(state, state.object(item.id).enclosing_asset)


def _lit(state: HouseWorld, enclosing: tuple[Entity, Entity] | None) -> bool:
    """Whether an (asset, part) pair is the heating part of a powered heat source that is shut if it has a lid."""
    if enclosing is None:
        return False
    asset, part = enclosing
    heated = HEAT_SOURCE.has(asset) and HEATS.has(part)
    return heated and POWERED.has(asset) and not state.object(asset.id).is_open


def _surroundings(state: HouseWorld, item: Entity) -> str:
    """The temperature an item is drifting toward where it is."""
    if HEAT_SOURCE.has(item) and POWERED.has(item):
        return "hot"
    enclosing = state.object(item.id).enclosing_asset
    if _lit(state, enclosing):
        return "hot"
    if enclosing is None or "cold-source" not in enclosing[0].predicates:
        return "room"
    return "frozen" if "freezes" in enclosing[1].predicates else "cold"


def _toward(state: HouseWorld, item: Entity) -> str:
    """The level next to an item's temperature on the way to its surroundings."""
    current = LEVELS.index(TEMPERATURE.of(item))
    return LEVELS[current + (1 if LEVELS.index(_surroundings(state, item)) > current else -1)]


class Drift(Transition):
    """A `heatable` item's temperature takes one step toward its surroundings once it has stayed apart from them a step's time."""

    name = "drift"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if HEATABLE.has(item)]

    def precondition(self, state: HouseWorld, item_id: int) -> bool:
        item = state.entities[item_id]
        return TEMPERATURE.of(item) != _surroundings(state, item)

    def duration_of(self, state: HouseWorld, item_id: int) -> int:
        item = state.entities[item_id]
        step = (TEMPERATURE.of(item), _toward(state, item))
        return STEP_SECONDS[tuple(sorted(step, key=LEVELS.index))]

    def effect(self, state: HouseWorld, item_id: int) -> None:
        item = state.entities[item_id]
        TEMPERATURE.set(item, _toward(state, item))


class Burn(Transition):
    """`burnable:<minutes>` food left hot in a lit heater that long is ruined."""

    name = "burning"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if BURNABLE.has(item)]

    def precondition(self, state: HouseWorld, item_id: int) -> bool:
        item = state.entities[item_id]
        hot = TEMPERATURE.of(item) == "hot" and in_lit_heater(state, item)
        return hot and not BURNED.has(item)

    def duration_of(self, state: HouseWorld, item_id: int) -> int:
        return BURNABLE.of(state.entities[item_id]) * 60

    def effect(self, state: HouseWorld, item_id: int) -> None:
        BURNED.set(state.entities[item_id])


def _cooked_on(state: HouseWorld, cookware: Entity, way: str) -> list[Entity]:
    """Items lying on the cookware's parts that cook this way."""
    parts = [part for part in state.kids(cookware.id, PART) if COOKS.of(part) == way]
    return [item for part in parts for item in state.kids(part.id, ITEM)]


def _cookware(state: HouseWorld, way: str) -> list[Entity]:
    """Items with a part that cooks this way."""
    holders = {state.parent(part.id): None for part in state.of(PART) if COOKS.of(part) == way}
    return [state.entities[holder_id] for holder_id in holders if kind(state.entities[holder_id]) == ITEM]


class Boiling(Transition):
    """Bring a vessel of liquid on heat to the boil, cooking any `boilable:<minutes>` food in it.

    A kettle and a pot of rice are one transition: with grain the water is drunk and the grain
    comes out cooked and portioned, with nothing the boiled water stays to be poured.
    """

    name = "boiling"
    duration = 3 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if LIQUID_CONTAINER.has(item)]

    def precondition(self, state: HouseWorld, vessel_id: int) -> bool:
        vessel = state.entities[vessel_id]
        self_heating = SELF_HEATING.has(vessel) and POWERED.has(vessel)
        on_heat = self_heating or TEMPERATURE.of(vessel) == "hot"
        # Water that has boiled has boiled; a vessel carried off loses its progress.
        fresh = LIQUID.has(vessel) and not BOILED.has(vessel)
        return fresh and on_heat and kind(state.object(vessel.id).holder) != AGENT

    def duration_of(self, state: HouseWorld, vessel_id: int) -> int:
        cooking = self._cooking(state, state.entities[vessel_id])
        if not cooking:
            return self.duration
        return max(BOILABLE.of(food) for food in cooking) * 60

    def effect(self, state: HouseWorld, vessel_id: int) -> None:
        vessel = state.entities[vessel_id]
        TEMPERATURE.set(vessel, "hot")
        BOILED.set(vessel)
        # A kettle cuts its own power; a ring is switched off by whoever lit it.
        if SELF_HEATING.has(vessel):
            POWERED.drop(vessel)
        cooking = self._cooking(state, vessel)
        if not cooking:
            return
        # The grain drank the water.
        LIQUID.drop(vessel)
        for food in cooking:
            BOILED.set(food)
            EDIBLE.set(food)
            PORTIONS.set(food, PORTIONABLE.of(food))

    @staticmethod
    def _cooking(state: HouseWorld, vessel: Entity) -> list[Entity]:
        """The raw boilable food in this vessel."""
        inside = _cooked_on(state, vessel, BOIL)
        return [food for food in inside if BOILABLE.has(food) and not BOILED.has(food)]


class Frying(Transition):
    """Cook the raw `fryable` food in a hot pan greased with oil; the oil is used up."""

    name = "frying"
    duration = 5 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(pan.id,) for pan in _cookware(state, FRY)]

    def precondition(self, state: HouseWorld, pan_id: int) -> bool:
        return bool(self._cooking(state, state.entities[pan_id]))

    def effect(self, state: HouseWorld, pan_id: int) -> None:
        pan = state.entities[pan_id]
        cooking = self._cooking(state, pan)
        COATED.drop(pan)
        for food in cooking:
            FRIED.set(food)
            EDIBLE.set(food)

    @staticmethod
    def _cooking(state: HouseWorld, pan: Entity) -> list[Entity]:
        """The raw food in a pan that can fry it: hot, oiled, and out of its shell."""
        if TEMPERATURE.of(pan) != "hot" or COATED.of(pan) != "oil":
            return []
        return [
            food
            for food in _cooked_on(state, pan, FRY)
            if FRYABLE.has(food)
            and not FRIED.has(food)
            and (not CRACKABLE.has(food) or CRACKED.has(food))
        ]


class Baking(Transition):
    """Cook the `bakeable` food on a tray for as long as the oven stays shut and lit.

    One deadline for the whole tray, timed from the shut lid: the longest `bakeable:<minutes>` on it.
    """

    name = "baking"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(tray.id,) for tray in _cookware(state, BAKE)]

    def precondition(self, state: HouseWorld, tray_id: int) -> bool:
        return bool(self._baking(state, state.entities[tray_id]))

    def duration_of(self, state: HouseWorld, tray_id: int) -> int:
        baking = self._baking(state, state.entities[tray_id])
        return max(BAKEABLE.of(food) for food in baking) * 60

    def effect(self, state: HouseWorld, tray_id: int) -> None:
        for food in self._baking(state, state.entities[tray_id]):
            BAKED.set(food)
            EDIBLE.set(food)

    @staticmethod
    def _baking(state: HouseWorld, tray: Entity) -> list[Entity]:
        """The unbaked food on a tray that sits in a lit, shut oven."""
        if not in_lit_heater(state, tray):
            return []
        on_tray = _cooked_on(state, tray, BAKE)
        return [food for food in on_tray if BAKEABLE.has(food) and not BAKED.has(food)]


class Toasting(Transition):
    """Brown the sliced `toastable` bread in a powered toaster, which then switches itself off."""

    name = "toasting"
    duration = 3 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(asset.id,) for asset in state.of(ASSET) if TOAST_APPLIANCE.has(asset)]

    def precondition(self, state: HouseWorld, toaster_id: int) -> bool:
        toaster = state.entities[toaster_id]
        return POWERED.has(toaster) and bool(self._loaded(state, toaster))

    def effect(self, state: HouseWorld, toaster_id: int) -> None:
        toaster = state.entities[toaster_id]
        loaded = self._loaded(state, toaster)
        POWERED.drop(toaster)
        for bread in loaded:
            TOASTED.set(bread)
            EDIBLE.set(bread)

    @staticmethod
    def _loaded(state: HouseWorld, toaster: Entity) -> list[Entity]:
        """The untoasted slices in the slots; a whole loaf does not toast."""
        return [
            bread
            for bread in state.object(toaster.id).contents
            if TOASTABLE.has(bread) and SLICED.has(bread) and not TOASTED.has(bread)
        ]


class Brewing(Transition):
    """Steep an unused `brewable:<liquid>` ingredient into the water of the vessel it sits in."""

    name = "brewing"
    duration = 3 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if LIQUID_CONTAINER.has(item)]

    def precondition(self, state: HouseWorld, vessel_id: int) -> bool:
        vessel = state.entities[vessel_id]
        return LIQUID.of(vessel) == "water" and self._ingredient(state, vessel) is not None

    def effect(self, state: HouseWorld, vessel_id: int) -> None:
        vessel = state.entities[vessel_id]
        ingredient = self._ingredient(state, vessel)
        LIQUID.set(vessel, BREWABLE.of(ingredient))
        USED.set(ingredient)

    @staticmethod
    def _ingredient(state: HouseWorld, vessel: Entity) -> Entity | None:
        return next((item for item in state.object(vessel.id).contents if BREWABLE.has(item) and not USED.has(item)), None)
