"""Liquids and poured substances: filling, pouring, coating, watering, drinking."""

from __future__ import annotations

from .transition import ActionTransition

from ..model.agents import Action
from ..model.house import HouseWorld
from ..model.graph import ITEM, PART, kind
from livinggrid.core.world import Entity
from ..model.keys import Property, State
from .cleaning import COATED, DIRTY, WASHABLE
from .switches import POWERED, SWITCHABLE


COATABLE = Property("coatable")
LIQUID_CONTAINER = Property("liquid-container")
POURABLE = Property("pourable")
SOURCE = Property("source")
WATERABLE = Property("waterable")
LIQUID = State("liquid")
TEMPERATURE = State("temperature", "room")
BOILED = State("boiled")
SOIL = State("soil")

# A substance rather than a piece: no hand takes it, only pouring and scooping move it.
LOOSE = Property("loose")


def _empty(vessel: Entity) -> None:
    """A vessel poured or drunk out holds nothing, at room temperature."""
    LIQUID.drop(vessel)
    TEMPERATURE.set(vessel, "room")
    BOILED.drop(vessel)


class Fill(ActionTransition):
    """Fill the held empty container from a running tap, a cooler or a bottle.

    The action targets the source, which lends its substance and its temperature.
    """

    name = "filling"
    verb = "fill"
    duration = 15

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        source = state.entities[action.target]
        held = state.agent(agent_id).hand_item
        # A tap must be running; a bottle has no power state at all.
        dispensing = SOURCE.has(source) and (not SWITCHABLE.has(source) or POWERED.has(source))
        empty_vessel = held is not None and held.id != source.id and LIQUID_CONTAINER.has(held) and not LIQUID.has(held)
        return dispensing and empty_vessel

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        source = state.entities[action.target]
        # A tap dispenses raw liquid, never boiled.
        vessel = state.agent(agent_id).hand_item
        LIQUID.set(vessel, SOURCE.of(source))
        TEMPERATURE.set(vessel, TEMPERATURE.of(source))
        BOILED.drop(vessel)


class Pour(ActionTransition):
    """The shared shape of pouring from the held item onto or into a reachable target.

    The four pours answer one verb; their conditions exclude each other by what the
    target is, so at most one of them ever starts.
    """

    verb = "pour"
    duration = 10


def _held_liquid(state: HouseWorld, agent_id: int, target: Entity) -> Entity | None:
    """The held pourable vessel, other than the target, that has liquid in it."""
    held = state.agent(agent_id).hand_item
    pourable_vessel = held is not None and held.id != target.id and POURABLE.has(held) and LIQUID_CONTAINER.has(held)
    return held if pourable_vessel and LIQUID.has(held) else None


class Water(Pour):
    """Empty a held vessel of water onto dry soil, which absorbs it."""

    name = "watering"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        if not WATERABLE.has(target) or SOIL.of(target) == "moist":
            return False
        held = _held_liquid(state, agent_id, target)
        return held is not None and LIQUID.of(held) == "water"

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        SOIL.set(state.entities[action.target], "moist")
        _empty(state.agent(agent_id).hand_item)


class Transfer(Pour):
    """Empty a held vessel into a reachable empty one; heat and `boiled` travel with the liquid."""

    name = "pouring"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        empty_vessel = kind(target) == ITEM and LIQUID_CONTAINER.has(target) and not LIQUID.has(target)
        return empty_vessel and _held_liquid(state, agent_id, target) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        held = state.agent(agent_id).hand_item
        target = state.entities[action.target]
        LIQUID.set(target, LIQUID.of(held))
        TEMPERATURE.set(target, TEMPERATURE.of(held))
        if BOILED.has(held):
            BOILED.set(target)
        _empty(held)


class Coat(Pour):
    """Coat a reachable `coatable` item from a held `source:<substance>`; the source is not used up."""

    name = "coating"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        held = state.agent(agent_id).hand_item
        uncoated = kind(target) == ITEM and COATABLE.has(target) and not COATED.has(target)
        source = held is not None and held.id != target.id and POURABLE.has(held) and SOURCE.has(held)
        return uncoated and source

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        substance = SOURCE.of(state.agent(agent_id).hand_item)
        target = state.entities[action.target]
        COATED.set(target, substance)


class PourLoose(Pour):
    """Tip the loose substance out of the held open pack onto a part that takes it."""

    name = "pouring-loose"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        contents = self._contents(state, agent_id)
        destination = state.entities[action.target]
        return contents is not None and kind(destination) == PART and contents.name in state.part(destination.id).spec.items

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.move(self._contents(state, agent_id).id, action.target)

    @staticmethod
    def _contents(state: HouseWorld, agent_id: int) -> Entity | None:
        """The substance inside the held container, if it is open."""
        held = state.agent(agent_id).hand_item
        if held is None or state.object(held.id).closed:
            return None
        return next((item for item in state.object(held.id).contents if LOOSE.has(item)), None)


class Drink(ActionTransition):
    """Empty a reachable liquid container, leaving a washable one dirty."""

    name = "drinking"
    verb = "drink"
    duration = 60

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        item = state.entities[action.target]
        return kind(item) == ITEM and LIQUID_CONTAINER.has(item) and LIQUID.has(item)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        item = state.entities[action.target]
        _empty(item)
        if WASHABLE.has(item):
            DIRTY.set(item)
