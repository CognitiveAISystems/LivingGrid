"""Cooking breakfast: fried eggs in the pan and toast in the slots.

Ends with the food cooked and the appliances off; `serve_portion` finds the pan
by looking, not by being told. One egg and one slice per resident at home.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.cleaning import COATED as COATED_STATE
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.food import CRACKED, EDIBLE, SLICED
from livinggrid.household.transitions.heat import FRIED, TOASTED
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import (
    KITCHEN_ROOMS,
    item_at_asset,
    open_step,
    part_of_type,
    residents_at_home,
    waiting_food,
    waste_part,
)
from .episode import CookingEpisode

# Enough for a full household for one morning, or for one person for four.
# Staging never refills the larder; `grocery_run` does, and readiness therefore
# asks the world what is in the fridge rather than what was staged into it.
EGG_COUNT = 4
LOAF_COUNT = 2
# What this cook produces, and therefore what standing cooked in the kitchen
# means breakfast has already been made.
DISHES = ("egg", "bread")


class CookBreakfastEpisode(CookingEpisode):
    name = "cook_breakfast"
    WINDOW: ClassVar[tuple[time, time]] = (time(7), time(7, 45))
    # Ten minutes to bring the pan up to heat, five to fry, three to toast,
    # and the rest is fetching and walking between the fridge, hob and table.
    timeout = 7_200

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._loaf = None
        self._portions = 1
        self._fried: set[int] = set()
        self._toasted: set[int] = set()

    def ready(self, state: HouseWorld) -> bool:
        # An exhausted larder must leave the routine unarmed rather than send
        # the cook to an empty fridge: staging never refills it. Breakfast
        # already standing cooked is the other reason not to start — nobody
        # fries a second round while the first is still in the pan.
        return (
            super().ready(state)
            and not waiting_food(state, DISHES)
            and len(self._stock(state, "egg")) >= len(residents_at_home(state))
            and bool(self._stock(state, "bread"))
        )

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        # One egg and one slice each, latched now: somebody leaving halfway
        # through must not shrink the breakfast already in the pan.
        self._portions = len(residents_at_home(state))
        # Re-bound each pass from the world: the staged stock was eaten days
        # ago and what is in the cupboard now came home in a shopping bag under
        # ids this episode never saw.
        self._restock(state, ("egg", "bread"))
        self._loaf = self._whole_loaf(state)
        # Read before anything is picked up: an item's parent becomes the hand the
        # moment it is, and this is where the tools have to go back. The
        # worktop fills with bread slices as the routine runs, so "put it on
        # the counter" is not a destination that survives the episode.
        self._homes = {key: state.parent(self._prop(key)) for key in ("knife", "oil")}

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"cook_breakfast required asset {key!r} is missing")
        return entity

    def _raw_eggs(self, state: HouseWorld) -> list[int]:
        """The eggs this run is cooking, still in their shells.

        Read off the ids latched at `on_start`, never re-queried: the larder's
        answer changes as eggs are lifted, and a cook who re-picked the first
        egg every tick would put one down to fetch the other for ever.
        """
        return [
            egg_id
            for egg_id in self.ctx.props["egg"]
            if (egg := self._item(state, egg_id)) is not None
            and not CRACKED.has(egg)
        ]

    def _whole_loaf(self, state: HouseWorld) -> int | None:
        for loaf_id in self.ctx.props["bread"]:
            loaf = self._item(state, loaf_id)
            if loaf is not None and not SLICED.has(loaf):
                return loaf_id
        return None

    def _frying(self, state: HouseWorld) -> list[Entity]:
        return state.kids(self._fry_part(state), ITEM)

    def _slices(self, state: HouseWorld) -> list[Entity]:
        """Every bread slice in the kitchen, wherever it currently rests."""
        return [
            node
            for node in state.entities.values()
            if kind(node) == ITEM and node.name == "bread" and SLICED.has(node)
        ]

    def _in_toaster(self, state: HouseWorld) -> list[Entity]:
        """The slices in the slots — the same thing `ToastCycle` acts on.

        A household loaf left standing in the toaster is not toast in the
        making: the appliance ignores anything unsliced, so counting it as
        loaded would leave the cook waiting on bread that can never brown.
        """
        slot = part_of_type(state, self._prop("toaster"), "slot")
        return [item for item in state.kids(slot, ITEM) if SLICED.has(item)]

    def _observe(self, state: HouseWorld) -> None:
        """Latch what this run has cooked, from its events.

        Progress cannot be read off the world: in a full household somebody
        serves the first egg out of the pan while the second is still frying.
        A cook who fried two eggs has fried them whether or not they are still
        there to be counted.
        """
        for event in self.last_tick_events(state):
            if event.name == "frying":
                self._fried.update(item.id for item in state.object(event.args[0]).contents if FRIED.has(item))
            elif event.name == "toasting":
                self._toasted.update(item.id for item in state.object(event.args[0]).contents if TOASTED.has(item))

    def done(self, state: HouseWorld) -> bool:
        self._observe(state)
        hob = self._asset(state, "hob")
        toaster = self._asset(state, "toaster")
        # An egg and a slice each, and the kitchen left safe. Where the food
        # goes next is somebody else's routine.
        return (
            len(self._fried) >= self._portions
            and len(self._toasted) >= self._portions
            and not POWERED.has(hob)
            and not POWERED.has(toaster)
            and not state.agent(self._agent_id).held
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        self._observe(state)
        hands = state.agent(agent_id).held
        hob_id = self._prop("hob")
        hob = self._asset(state, "hob")
        if POWERED.has(hob) and state.object(hob.id).is_open:
            if not state.agent(agent_id).faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Intent("close", target=hob_id)

        shell = next(
            (i for i in hands if getattr(self._item(state, i), "name", "") == "egg-shell"),
            None,
        )
        if shell is not None:
            return self._bin_step(state, agent_id, shell)

        step = self._fry_step(state, agent_id, hands)
        if step is not None:
            return step
        step = self._toast_step(state, agent_id, hands)
        if step is not None:
            return step
        return self._tidy_step(state, hands)

    def _bin_step(self, state: HouseWorld, agent_id: int, shell: int) -> Action | Intent | None:
        """Rubbish goes in the bin before anything else is picked up."""
        bin_id = self._prop("bin")
        ashcan = self._asset(state, "bin")
        if not state.agent(agent_id).faces(bin_id):
            return Intent("go_to", target=bin_id)
        if state.object(ashcan.id).closed:
            return Intent("open", target=bin_id)
        return Action(
            "place",
            target=shell,
            position=waste_part(state, bin_id),
        )

    def _fry_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Pan on the hob, greased, eggs cracked in, heat on until fried."""
        agent = state.agent(agent_id)
        hob_id = self._prop("hob")
        hob = self._asset(state, "hob")
        pan_id = self._prop("pan")
        pan = self._item(state, pan_id)
        if pan is None:
            raise RuntimeError("cook_breakfast pan disappeared")

        if len(self._fried) >= self._portions:
            if POWERED.has(hob):
                return Intent("turn_off", target=hob_id)
            return None

        cooking = self._frying(state)
        if not item_at_asset(state, pan_id, hob_id):
            if pan_id not in hands:
                return Intent("pickup", target=pan_id)
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("place", target=pan_id, position=hob_id)

        oil_id = self._prop("oil")
        if not COATED_STATE.has(pan):
            if oil_id not in hands:
                return Intent("pickup", target=oil_id)
            return Intent("pour", target=pan_id)
        # The bottle goes back before an egg is fetched: cracking one-handed
        # while still holding the oil is not what a cook does.
        if oil_id in hands:
            return self._put_back(state, "oil")

        if len(cooking) < self._portions:
            raw = self._raw_eggs(state)
            if not raw:
                return None
            fridge_id = self._prop("fridge")
            fridge = self._asset(state, "fridge")
            egg_id = raw[0]
            if egg_id not in hands:
                step = open_step(state, self._egg_part(state, egg_id))
                if step is not None:
                    return step
                return Intent("pickup", target=egg_id)
            if state.object(fridge.id).is_open and agent.faces(fridge_id):
                return Intent("close", target=fridge_id)
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("crack", target=self._fry_part(state))

        if not POWERED.has(hob):
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            # A small kitchen has no separate stove, so the rings belong to the
            # oven — and the oven only heats with its door shut, whoever left
            # it open. Closing it is what anybody would do before lighting it.
            if state.object(hob.id).is_open:
                return Intent("close", target=hob_id)
            return Intent("turn_on", target=hob_id)
        return Action("wait")

    def _egg_part(self, state: HouseWorld, egg_id: int) -> int | None:
        egg = self._item(state, egg_id)
        return state.parent(egg.id) if egg is not None else None

    def _toast_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Slice the loaf on the worktop, then brown two slices."""
        agent = state.agent(agent_id)
        toaster_id = self._prop("toaster")
        toaster = self._asset(state, "toaster")
        done_count = len(self._toasted)
        if done_count >= self._portions:
            return None

        slices = self._slices(state)
        if not slices:
            return self._slice_step(state, agent_id, hands)

        loaded = self._in_toaster(state)
        # Only untoasted slices are work: counting the browned ones still in
        # the slots would keep switching a finished toaster back on forever.
        waiting = [i for i in loaded if not TOASTED.has(i)]
        if len(waiting) < self._portions - done_count:
            in_slots = {i.id for i in loaded}
            spare = next(
                (
                    item
                    for item in slices
                    if item.id not in in_slots and not TOASTED.has(item)
                ),
                None,
            )
            if spare is not None:
                if spare.id not in hands:
                    return Intent("pickup", target=spare.id)
                if not agent.faces(toaster_id):
                    return Intent("go_to", target=toaster_id)
                return Action("place", target=spare.id, position=toaster_id)

        if not waiting:
            # Nothing left to brown and no more bread to load.
            return None
        if not POWERED.has(toaster):
            if not agent.faces(toaster_id):
                return Intent("go_to", target=toaster_id)
            return Intent("turn_on", target=toaster_id)
        # The cycle pops the toaster off again as the slices brown.
        return Action("wait")

    def _slice_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        agent = state.agent(agent_id)
        counter_id = self._prop("counter")
        knife_id = self._prop("knife")
        loaf = self._item(state, self._loaf)
        if loaf is None:
            return None

        # On the worktop, not merely somewhere in the unit: a loaf still in the
        # drawer under it is at the same asset and out of reach.
        worktop = part_of_type(state, counter_id, "top")
        if worktop is None:
            return None
        if state.parent(loaf.id) != worktop:
            if self._loaf not in hands:
                step = open_step(state, state.parent(loaf.id))
                if step is not None:
                    return step
                return Intent("pickup", target=self._loaf)
            if not agent.faces(counter_id):
                return Intent("go_to", target=counter_id)
            return Action("place", target=self._loaf, position=worktop)

        if knife_id not in hands:
            step = open_step(state, self._knife_part(state))
            if step is not None:
                return step
            return Intent("pickup", target=knife_id)
        if not agent.faces(counter_id):
            return Intent("go_to", target=counter_id)
        return Action("slice", target=self._loaf)

    def _knife_part(self, state: HouseWorld) -> int | None:
        knife = self._item(state, self._prop("knife"))
        return state.parent(knife.id) if knife is not None else None

    def _tidy_step(self, state: HouseWorld, hands: list[int]) -> Action | Intent | None:
        """The tools go back where they came from, and the cook is finished."""
        for key in ("knife", "oil"):
            if self._prop(key) in hands:
                return self._put_back(state, key)
        return None


class CookBreakfastScenario(Scenario):
    name = "cook_breakfast"
    description = (
        "Somebody cooks breakfast for the household: a pan goes on the hob and "
        "is greased with oil, eggs are cracked into it and the shells binned, "
        "a loaf is sliced and the slices browned in the toaster, and a fried "
        "egg and a slice of toast are left ready for whoever serves them."
    )
    scenes = ("home",)
    actors = (Actor(("adult", PRESENT)),)
    repeats = -1
    # One breakfast a day, and the morning window is narrow enough that the
    # gap only has to outlast it.
    gaps = (20 * 3_600,)
    props = (
        # Either a hob or the oven's cooktop: a small kitchen has no separate
        # stove, and both carry heated burners.
        Prop(
            key="hob",
            kind="asset",
            types=("stove", "oven"),
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="pan",
        ),
        Prop(
            key="toaster",
            kind="asset",
            type="toaster",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="bread",
        ),
        # A lived-in fridge is already full of groceries, so the claim asks for
        # a modest amount of room and lets staging raise the shelf to fit the
        # rest: asking for the whole supply up front binds no fridge at all.
        Prop(
            key="fridge",
            kind="asset",
            type="fridge",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="egg",
        ),
        Prop(
            key="counter",
            kind="asset",
            type="countertop",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="bread",
        ),
        Prop(
            key="bin",
            kind="asset",
            type="ashcan",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="egg-shell",
        ),
        Prop(
            key="pan",
            type="pan",
            rooms=KITCHEN_ROOMS,
            assets=("countertop",),
            lacks=(COATED_STATE, DIRTY),
        ),
        Prop(
            key="oil",
            type="oil",
            rooms=KITCHEN_ROOMS,
            assets=("countertop",),
        ),
        Prop(
            key="knife",
            type="knife",
            rooms=KITCHEN_ROOMS,
            assets=("countertop",),
            inside=None,
        ),
        Prop(
            key="egg",
            type="egg",
            count=EGG_COUNT,
            rooms=KITCHEN_ROOMS,
            assets=("fridge",),
            lacks=(EDIBLE, CRACKED, FRIED),
        ),
        # Bread lives out on the worktop, which is also where it gets sliced.
        Prop(
            key="bread",
            type="bread",
            count=LOAF_COUNT,
            rooms=KITCHEN_ROOMS,
            assets=("countertop",),
            lacks=(EDIBLE, SLICED, TOASTED),
        ),
    )
    episodes = (CookBreakfastEpisode,)
