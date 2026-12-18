"""Recurring daytime tea-preparation routine.

The full loop: fill the kettle at the tap, boil it, pour, steep a teabag,
drink, and leave the used mug in the sink. Nothing is staged pre-filled, so the
routine repeats until the pack of teabags or the clean mugs run out.
"""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.heat import USED
from livinggrid.household.transitions.liquids import BOILED, LIQUID, TEMPERATURE
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import part_of_type, waste_part

TEA_ROOMS = ("kitchen", "office-kitchen")
TEABAG_COUNT = 8


class TeaBreakEpisode(Episode):
    name = "tea_break"
    WINDOW: ClassVar[tuple[time, time]] = (time(10), time(17))
    # Boiling costs 180 ticks and steeping another 180, so the default 900-tick
    # budget leaves no room for walking between the tap, counter and table.
    timeout = 2_400
    priority = Priority.IDLE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._mug_id = None

    @property
    def required_stations(self) -> set[int]:
        return set(self.ctx.props["tap"])

    def on_start(self, state: HouseWorld, rng) -> None:
        # Whichever mug is clean now, not the one staged hours ago: the last
        # break left its mug in the sink and nobody owns a cupboard.
        self._mug_id = self._clean_mug(state) or self._prop("mug")

    def _clean_mug(self, state: HouseWorld) -> int | None:
        return next(iter(self.prop_candidates(state, "mug")), None)

    def _item(self, state: HouseWorld, item_id: int) -> Entity:
        entity = state.entities.get(item_id)
        if kind(entity) != ITEM:
            raise RuntimeError(f"tea_break required item {item_id!r} is missing from the world")
        return entity

    def _fresh_teabag(self, state: HouseWorld) -> int | None:
        """The first teabag still able to brew, or None when the pack is out."""
        for teabag_id in self.ctx.props["teabag"]:
            teabag = state.entities.get(teabag_id)
            if kind(teabag) == ITEM and not USED.has(teabag):
                return teabag_id
        return None

    def _basin(self, state: HouseWorld) -> int | None:
        return part_of_type(state, self._prop("tap"), "basin")

    def ready(self, state: HouseWorld) -> bool:
        # A consumed pack or a sink full of yesterday's mugs must leave the
        # routine unarmed, never raise mid-run.
        return (
            super().ready(state)
            and self._fresh_teabag(state) is not None
            and self._clean_mug(state) is not None
        )

    def done(self, state: HouseWorld) -> bool:
        mug = self._item(state, self._mug_id)
        kettle = self._item(state, self._prop("kettle"))
        tap = state.entities[self._prop("tap")]
        waste_bin = state.entities[self._prop("waste-bin")]
        return (
            self.did("drinking", self._mug_id)
            and self._mug_settled(state, mug)
            and not LIQUID.has(mug)
            and not self._bags_inside(state, self._mug_id)
            and not POWERED.has(kettle)
            and not POWERED.has(tap)
            and not state.object(waste_bin.id).is_open
            and not state.agent(self._agent_id).held
        )

    def _mug_settled(self, state: HouseWorld, mug: Entity) -> bool:
        if state.parent(mug.id) == self._basin(state):
            return True
        enclosing = state.object(mug.id).enclosing_asset
        return enclosing is not None and enclosing[0].name == "dishwasher"

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        if agent_id != self._agent_id or not PRESENT.has(state.entities[agent_id]):
            return None
        tap_id = self._prop("tap")
        counter_id = self._prop("counter")
        work_part_id = self._prop("work-part")
        waste_bin_id = self._prop("waste-bin")
        kettle_id = self._prop("kettle")
        mug_id = self._mug_id
        kettle = self._item(state, kettle_id)
        mug = self._item(state, mug_id)
        tap = state.entities[tap_id]
        waste_bin = state.entities[waste_bin_id]
        hands = state.agent(agent_id).held

        # Interruption must not leave a running tap behind while the actor
        # walks off to recover a moved kettle.
        if POWERED.has(tap) and kettle_id not in hands:
            return Intent("turn_off", target=tap_id)

        if self.did("drinking", self._mug_id):
            if POWERED.has(kettle):
                return Intent("turn_off", target=kettle_id)

            used_bag_id = next(iter(self._bags_inside(state, mug_id)), None)
            if used_bag_id is not None:
                if mug_id in hands:
                    return Intent("place", target=work_part_id, item=mug_id)
                return Intent("pickup", target=used_bag_id)
            held_bag = next(
                (item_id for item_id in hands if item_id in self.ctx.props["teabag"]),
                None,
            )
            if held_bag is not None:
                if state.object(waste_bin.id).closed:
                    return Intent("open", target=waste_bin_id)
                return Intent("place", target=waste_part(state, waste_bin_id), item=held_bag)

            # The mug is dirty and stays dirty: it waits in the sink for the
            # dishwasher, the way a used cup waits in a real kitchen.
            basin = self._basin(state)
            if not self._mug_settled(state, mug):
                if mug_id in hands:
                    return Intent("place", target=basin, item=mug_id)
                return Intent("pickup", target=mug_id)

            if state.object(waste_bin.id).is_open:
                return Intent("close", target=waste_bin_id)
            return None

        if LIQUID.of(mug) not in (None, "water"):
            if mug_id in hands:
                return Intent("drink", target=mug_id)
            return Intent("pickup", target=mug_id)

        if LIQUID.of(mug) == "water":
            if kettle_id in hands:
                return Intent("place", target=counter_id, item=kettle_id)
            teabag_id = self._fresh_teabag(state)
            if teabag_id is None:
                return None
            if teabag_id in hands:
                return Intent("place", target=mug_id, item=teabag_id)
            if self._steeping(state, mug):
                return Action("wait")
            return Intent("pickup", target=teabag_id)

        # Key on `boiled`, not on temperature: the kettle switches itself off
        # and then cools, but the water stays boiled and fit to pour.
        if BOILED.has(kettle):
            if kettle_id not in hands:
                return Intent("pickup", target=kettle_id)
            return Intent("pour", target=mug_id)

        if LIQUID.of(kettle) == "water":
            if kettle_id in hands:
                # Close the tap while still standing at it.
                if POWERED.has(tap):
                    return Intent("turn_off", target=tap_id)
                return Intent("place", target=counter_id, item=kettle_id)
            if not POWERED.has(kettle):
                return Intent("turn_on", target=kettle_id)
            return Action("wait")

        if kettle_id not in hands:
            return Intent("pickup", target=kettle_id)
        if not POWERED.has(tap):
            return Intent("turn_on", target=tap_id)
        return Intent("fill", target=tap_id)

    def _bags_inside(self, state: HouseWorld, mug_id: int) -> set[int]:
        result: set[int] = set()
        for part_id in state.children.get(mug_id, ()):
            for child_id in state.children.get(part_id, ()):
                if child_id in self.ctx.props["teabag"]:
                    result.add(child_id)
        return result

    def _steeping(self, state: HouseWorld, mug: Entity) -> bool:
        """Whether a fresh teabag is already sitting in the mug."""
        for part_id in state.children.get(mug.id, ()):
            for child_id in state.children.get(part_id, ()):
                if child_id in self.ctx.props["teabag"]:
                    child = state.entities.get(child_id)
                    if kind(child) == ITEM and not USED.has(child):
                        return True
        return False


class TeaBreakScenario(Scenario):
    name = "tea_break"
    description = "A resident or employee makes a cup of tea and drinks it."
    scenes = ("home", "office")
    actors = (Actor((PRESENT,)),)
    props = (
        Prop(
            key="tap",
            kind="asset",
            type="sink",
            rooms=TEA_ROOMS,
            policy="require",
            part_item_type="mug",
        ),
        Prop(
            key="counter",
            kind="asset",
            type="countertop",
            rooms=TEA_ROOMS,
            policy="require",
        ),
        Prop(
            key="work-part",
            kind="asset",
            type="table",
            rooms=TEA_ROOMS,
            policy="require",
        ),
        Prop(
            key="waste-bin",
            kind="asset",
            type="ashcan",
            rooms=TEA_ROOMS,
            policy="require",
            part_item_type="teabag",
        ),
        Prop(
            key="kettle",
            type="kettle",
            lacks=(LIQUID, BOILED, POWERED),
            states={TEMPERATURE: "room"},
            rooms=TEA_ROOMS,
            assets=("countertop",),
        ),
        Prop(
            key="mug",
            type="mug",
            lacks=(LIQUID, DIRTY),
            states={TEMPERATURE: "room"},
            rooms=TEA_ROOMS,
            assets=("table", "countertop"),
            owner_role=0,
        ),
        Prop(
            key="teabag",
            type="teabag",
            count=TEABAG_COUNT,
            lacks=(USED,),
            rooms=TEA_ROOMS,
            assets=("cabinet",),
        ),
    )
    repeats = -1
    gaps = (2 * 3_600,)
    episodes = (TeaBreakEpisode,)
