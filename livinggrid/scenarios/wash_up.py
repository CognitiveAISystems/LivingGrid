"""Empty and wash the pan and pot after the household's meals are over."""

from __future__ import annotations

from datetime import time
from random import Random

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.food import BURNED, FOOD
from livinggrid.household.transitions.liquids import LOOSE

from livinggrid.living.episode import Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .hygiene import HygieneEpisode
from .meal import MEAL_WINDOWS
from livinggrid.living.queries import (
    COOKWARE,
    DINING_ROOMS,
    KITCHEN_ROOMS,
    holds_food,
    part_of_type,
    room_type,
    standing_on,
    waste_part,
)

WASH_KIT = ("soap", "sponge")
EVENING_CLEANUP_WINDOW = (time(20, 30), time(22, 30))


def _is_burned(state: HouseWorld, item_id: int) -> bool:
    item = state.entities.get(item_id)
    return (
        kind(item) == ITEM
        and FOOD.has(item)
        and BURNED.has(item)
    )


def dirty_cookware(state: HouseWorld) -> list[int]:
    """Pans and pots left dirty where the household eats and cooks."""
    return sorted(
        item_id
        for item_id, item in state.entities.items()
        if kind(item) == ITEM
        and item.name in COOKWARE
        and DIRTY.has(item)
        and room_type(state, item_id) in DINING_ROOMS
    )


def rubbish(state: HouseWorld, bin_id: int) -> list[int]:
    """Burned food, plus leftovers once the day's meals are over.

    Only what the bag will take: a bin that refuses a thing is not somewhere it
    can be carried to, and the walk would be repeated for ever.
    """
    sack = waste_part(state, bin_id)
    if sack is None:
        return []
    leftovers: set[int] = set()
    if state.outdoors.within(EVENING_CLEANUP_WINDOW):
        for cookware_id in dirty_cookware(state):
            for part_id in state.children.get(cookware_id, ()):
                leftovers.update(state.children.get(part_id, ()))
    return sorted(
        item_id
        for item_id, item in state.entities.items()
        if (_is_burned(state, item_id) or item_id in leftovers)
        and kind(item) == ITEM
        and FOOD.has(item)
        and standing_on(state, item_id) != bin_id
        and room_type(state, item_id) in DINING_ROOMS
        and state.part(sack).accepts(item.name)
    )


class WashUpEpisode(HygieneEpisode):
    """Bin what burned, then scrub the cookware with the soaped sponge."""

    name = "wash_up"
    # No window of its own: washing up follows a meal rather than a clock, and
    # `ready` keeps it out of the sittings themselves. Measured at 279 ticks for
    # one pan and 1436 for two plus the bin trip; more than that buys nothing
    # and costs arming, the scheduler refusing a routine whose whole timeout
    # would run into a reserved benchmark episode.
    timeout = 1_800
    priority = Priority.CHORE
    ITEM_KEYS = WASH_KIT
    SOAP_KEY = "soap"
    SCRUB_KEY = "sponge"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        # Where each pan stood before it went into the sink, so it goes back
        # onto its own ring rather than anywhere that would take it.
        self._stood: dict[int, int | None] = {}

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        super().on_start(state, rng)
        self._stood = {
            item_id: state.parent(item_id) for item_id in dirty_cookware(state)
        }

    def ready(self, state: HouseWorld) -> bool:
        # Never during a sitting: the pan on the hob may still be somebody's
        # second helping, and the sink is no place to be while a meal is on.
        cookware = dirty_cookware(state)
        waste = self._rubbish(state)
        saved_food = any(holds_food(state, item_id) for item_id in cookware)
        return (
            super().ready(state)
            and not any(state.outdoors.within(window) for window in MEAL_WINDOWS)
            and bool(cookware or waste)
            and (
                not saved_food
                or bool(waste)
                or state.outdoors.within(EVENING_CLEANUP_WINDOW)
            )
        )

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"wash_up required asset {key!r} is missing")
        return entity

    def _rubbish(self, state: HouseWorld) -> list[int]:
        return rubbish(state, self._prop("bin"))

    def _basin(self, state: HouseWorld) -> int | None:
        return part_of_type(state, self._prop("sink"), "basin")

    def _cookware(self, state: HouseWorld) -> list[int]:
        return [item_id for item_id in dirty_cookware(state) if not holds_food(state, item_id)]

    def done(self, state: HouseWorld) -> bool:
        if (
            self._rubbish(state)
            or state.agent(self._agent_id).held
            or not state.object(self._asset(state, "bin").id).closed
        ):
            return False
        if self._cookware(state):
            # Somebody else has the sponge, so the pans stay in the sink to
            # soak — which is where a person leaves them too.
            return not self._kit_available(state) and self._sink_step(state, []) is None
        return self._cookware_home(state) and self._kit_home(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        hands = state.agent(agent_id).held
        step = self._bin_step(state, agent_id, hands)
        if step is not None:
            return step
        if self._cookware(state):
            return (
                self._sink_step(state, hands)
                or self._soap_step(state)
                or self._scrub_step(state)
            )
        return (
            self._return_step(state, hands)
            or self._restore_step(state)
            or self._shut_bin_step(state, agent_id)
        )

    def _bin_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Discard unwanted food, finishing with what is already in hand: leftovers lifted off a pan are rubbish no longer lying in it."""
        agent = state.agent(agent_id)
        discarding = set(self._rubbish(state)) | {item_id for item_id in hands if FOOD.has(state.entities[item_id])}
        bin_id = self._prop("bin")
        candidates = [
            item_id
            for item_id in sorted(discarding)
            if item_id in state.entities and standing_on(state, item_id) != bin_id
        ]
        if not candidates:
            return None
        target = candidates[0]
        food = state.entities.get(target)
        part = state.entities.get(state.parent(food.id)) if kind(food) == ITEM else None
        holder = (
            state.entities.get(state.parent(part.id))
            if kind(part) == PART and state.parent(part.id) is not None
            else None
        )
        if kind(food) == ITEM and LOOSE.has(food):
            if kind(holder) != ITEM:
                return None
            if holder.id not in hands:
                return Intent("pickup", target=holder.id)
            if not agent.faces(bin_id):
                return Intent("go_to", target=bin_id)
            if state.object(self._asset(state, "bin").id).closed:
                return Intent("open", target=bin_id)
            return Action("pour", target=waste_part(state, bin_id))
        if target not in hands:
            return Intent("pickup", target=target)
        if not agent.faces(bin_id):
            return Intent("go_to", target=bin_id)
        if state.object(self._asset(state, "bin").id).closed:
            return Intent("open", target=bin_id)
        return Action(
            "place", target=target, position=waste_part(state, bin_id)
        )

    def _sink_step(self, state: HouseWorld, hands: list[int]) -> Intent | None:
        """Every dirty pan into the basin; None once they are all in it."""
        basin = self._basin(state)
        for item_id in self._cookware(state):
            if state.parent(item_id) == basin:
                continue
            if item_id in hands:
                return Intent("place", target=basin, item=item_id)
            return Intent("pickup", target=item_id)
        return None

    def _scrub_step(self, state: HouseWorld) -> Intent | None:
        """Take the soaped sponge and scrub what is in the sink."""
        if not self._kit_available(state):
            return None
        held = self._held_key(state)
        if held == self.SCRUB_KEY:
            return Intent("rub", target=self._cookware(state)[0])
        if held is not None:
            return Intent("place", target=self._home[held])
        return Intent("pickup", target=self._items[self.SCRUB_KEY])

    def _cookware_home(self, state: HouseWorld) -> bool:
        return all(
            item_id not in state.entities or state.parent(item_id) == home
            for item_id, home in self._stood.items()
        )

    def _return_step(self, state: HouseWorld, hands: list[int]) -> Intent | None:
        """Each washed pan back onto the ring it came off."""
        for item_id, home in self._stood.items():
            item = state.entities.get(item_id)
            if home is None or item is None or state.parent(item.id) == home:
                continue
            if item_id in hands:
                return Intent("place", target=home, item=item_id)
            return Intent("pickup", target=item_id)
        return None

    def _shut_bin_step(self, state: HouseWorld, agent_id: int) -> Intent | None:
        if not state.object(self._asset(state, "bin").id).is_open:
            return None
        if not state.agent(agent_id).faces(self._prop("bin")):
            return Intent("go_to", target=self._prop("bin"))
        return Intent("close", target=self._prop("bin"))


class WashUpScenario(Scenario):
    name = "wash_up"
    description = (
        "Somebody washes up after a meal: what burned goes in the bin, the "
        "dirty pan and pot go into the sink, and a soaped sponge scrubs them "
        "clean before they go back where they stood."
    )
    scenes = ("home",)
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (0,)
    props = (
        # The kitchen sink rather than the washbasin: only this one holds a
        # basin a pan fits in.
        Prop(
            key="sink",
            kind="asset",
            type="sink",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="pan",
        ),
        Prop(
            key="bin",
            kind="asset",
            type="ashcan",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="pack",
        ),
        Prop(
            key="soap",
            type="dish-soap",
            rooms=KITCHEN_ROOMS,
            assets=("sink", "countertop"),
            inside=None,
        ),
        Prop(
            key="sponge",
            type="sponge",
            rooms=KITCHEN_ROOMS,
            assets=("sink", "countertop"),
            inside=None,
        ),
    )
    episodes = (WashUpEpisode,)
