"""Cooking dinner: a pot of rice and a pan of chicken, left on the hob.

Rice is a substance: poured from its pack and boiled as one thing, neither
countable nor liftable, so only a ladle gets a helping out of the pot.

Two rings run at once. The rice needs twenty-odd minutes and the chicken fifteen,
so the cook starts the pot and cuts the meat while the water comes up. The hob's
single switch lighting both rings is a recorded gap in the world.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import OPEN
from livinggrid.household.transitions.cleaning import COATED as COATED_STATE
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.food import EDIBLE, HALF, SLICED
from livinggrid.household.transitions.heat import BOIL, COOKS, FRIED, HEATS
from livinggrid.household.transitions.liquids import BOILED, LIQUID, TEMPERATURE
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import (
    KITCHEN_ROOMS,
    item_at_asset,
    item_inside,
    open_step,
    part_of_type,
    residents_at_home,
    waiting_food,
    waste_part,
)
from .episode import CookingEpisode

# One pack of rice, which the catalog says is four helpings however many sit
# down, and a piece of chicken halved for every two people. The supply is
# staged once and never refilled — the same finite larder the other two cooks
# keep.
CHICKEN_COUNT = 4
# What this cook produces, and therefore what standing cooked in the kitchen
# means dinner has already been made.
DISHES = ("rice", "chicken_meat")


class CookDinnerEpisode(CookingEpisode):
    name = "cook_dinner"
    WINDOW: ClassVar[tuple[time, time]] = (time(17), time(17, 45))
    # Ten minutes for the pot to come up to heat and twelve to boil, five to
    # fry, and the rest is fetching and walking between tap, hob and table.
    timeout = 10_800
    # The pot is not among them: it stays on the ring it boiled on, whereas
    # stowing a tool frees a hand mid-recipe.
    tool_keys: ClassVar[tuple[str, ...]] = ("knife", "oil", "salt")

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._pieces = 1
        self._fried: set[int] = set()

    def ready(self, state: HouseWorld) -> bool:
        # An exhausted larder leaves the routine unarmed rather than sending
        # the cook to an empty cupboard; `grocery_run` is what refills it. A
        # sealed pack and a sealed tray, because an opened one has been cooked
        # from already, and dinner still standing on the hob is the other
        # reason not to start.
        return (
            super().ready(state)
            and not waiting_food(state, DISHES)
            and bool(self._stock(state, "pack"))
            and bool(self._stock(state, "tray"))
        )

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        # A piece of chicken halves into two, so half a piece each — rounded up,
        # because nobody sits down to no meat.
        self._pieces = -(-len(residents_at_home(state)) // 2)
        # Re-bound each pass from the world: the staged stock was eaten days
        # ago and what is in the cupboard now came home in a shopping bag under
        # ids this episode never saw.
        self._restock(state, ("pack", "tray"))
        self.ctx.props["rice"] = self._packed(state, self._prop("pack"))
        self.ctx.props["chicken"] = self._packed(state, self._prop("tray"))
        # Read before anything is picked up: an item's parent becomes the hand the
        # moment it is, and this is where the tools have to go back.
        self._homes = {key: state.parent(self._prop(key)) for key in self.tool_keys}

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"cook_dinner required asset {key!r} is missing")
        return entity

    def _raw_chicken(self, state: HouseWorld, count: int | None = None) -> list[int]:
        """The pieces this run is cooking, not halved yet.

        `count` limits the question to the first few of them, which is how the
        batch is sized to the household: the *first* two pieces are dinner for
        four, and taking two off the front of what is left would work through
        the whole larder a piece at a time.
        """
        staged = self.ctx.props["chicken"]
        return [
            item_id
            for item_id in (staged if count is None else staged[:count])
            if (item := self._item(state, item_id)) is not None and not HALF.has(item)
        ]

    def _boil_part(self, state: HouseWorld) -> int | None:
        return state.object(self._prop("pot")).part_with(COOKS, BOIL)

    def _ring(self, state: HouseWorld, index: int) -> str:
        rings = [
            part_id
            for part_id in sorted(state.children.get(self._prop("hob"), ()))
            if kind(part := state.entities.get(part_id)) == PART
            and HEATS.has(part)
        ]
        return rings[index]

    def _mass(self, state: HouseWorld) -> Entity | None:
        """The rice, wherever this run has got it to."""
        return self._item(state, self._prop("rice"))

    def _in_pot(self, state: HouseWorld) -> bool:
        mass = self._mass(state)
        return mass is not None and state.parent(mass.id) == self._boil_part(state)

    @property
    def _boiled(self) -> bool:
        return any(event.name == "boiling" for event in self.trace)

    @property
    def _salted(self) -> bool:
        return any(event.name == "sprinkling" for event in self.trace)

    def _pack_spent(self, state: HouseWorld) -> bool:
        """Whether the pack has been tipped out and is now rubbish."""
        return self._in_pot(state) or self._boiled

    def _observe(self, state: HouseWorld) -> None:
        """Latch what this run has fried: the event names the pan, and what was in it is only there to be read on that tick.

        Progress cannot be read off the world: somebody may serve the first
        helping out of the pan while the cook is still putting the knife away.
        """
        for event in self.last_tick_events(state):
            if event.name == "frying":
                self._fried.update(item.id for item in state.object(event.args[0]).contents if FRIED.has(item))

    def done(self, state: HouseWorld) -> bool:
        self._observe(state)
        hob = self._asset(state, "hob")
        # Both rings off, the packaging binned, and the pot and the pan left
        # standing on the hob for whoever serves out of them.
        return (
            self._boiled
            and len(self._fried) >= 2 * self._pieces
            and not POWERED.has(hob)
            and self._tray_settled(state)
            and item_at_asset(state, self._prop("pot"), self._prop("hob"))
            and item_at_asset(state, self._prop("pan"), self._prop("hob"))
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

        for step in (
            self._bin_step,
            self._boil_step,
            self._fry_step,
            self._heat_step,
        ):
            action = step(state, agent_id, hands)
            if action is not None:
                return action
        return self._tidy_step(state, hands)

    def _bin_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Empty packaging goes in the bin before anything else is picked up."""
        rubbish = next(
            (
                item_id
                for item_id in (self._prop("pack"), self._prop("tray"))
                if item_id in hands and self._is_empty(state, item_id)
            ),
            None,
        )
        if rubbish is None:
            return None
        bin_id = self._prop("bin")
        if not state.agent(agent_id).faces(bin_id):
            return Intent("go_to", target=bin_id)
        if state.object(self._asset(state, "bin").id).closed:
            return Intent("open", target=bin_id)
        return Action(
            "place",
            target=rubbish,
            position=waste_part(state, bin_id),
        )

    def _tray_settled(self, state: HouseWorld) -> bool:
        """Whether the chicken tray is where it belongs.

        A small household takes one piece out of a tray of four, and packaging
        with food still in it is not rubbish — it stays on the fridge shelf
        until the day it comes out empty.
        """
        tray_id = self._prop("tray")
        return not self._is_empty(state, tray_id) or item_inside(state, tray_id, self._prop("bin"))

    def _is_empty(self, state: HouseWorld, container_id: int) -> bool:
        return not any(
            state.children.get(part_id, ())
            for part_id in state.children.get(container_id, ())
        )

    def _boil_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Rice into the pot, salt over it, and the ring lit under it."""
        agent = state.agent(agent_id)
        if self._boiled:
            return None
        hob_id = self._prop("hob")

        step = self._pot_step(state, agent_id, hands)
        if step is not None:
            return step

        if not self._pack_spent(state):
            pack_id = self._prop("pack")
            pack = self._item(state, pack_id)
            if pack is None:
                raise RuntimeError("cook_dinner rice pack disappeared")
            if pack_id not in hands:
                step = self._stow_step(state, hands)
                if step is not None:
                    return step
                # Opened where it lies, cupboard first and then the pack: a
                # sealed pack in a fist is not something anybody wrestles with.
                step = open_step(state, state.parent(pack.id))
                if step is not None:
                    return step
                if state.object(pack.id).closed:
                    return Intent("open", target=pack_id)
                return Intent("pickup", target=pack_id)
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("pour", target=self._boil_part(state))

        if not self._salted:
            salt_id = self._prop("salt")
            if salt_id not in hands:
                step = self._stow_step(state, hands, keep="salt")
                if step is not None:
                    return step
                step = open_step(state, self._homes.get("salt"))
                if step is not None:
                    return step
                return Intent("pickup", target=salt_id)
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("sprinkle", target=self._boil_part(state))

        hob = self._asset(state, "hob")
        if not POWERED.has(hob):
            step = self._stow_step(state, hands)
            if step is not None:
                return step
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            # A small kitchen has no separate stove, so the rings belong to the
            # oven — and the oven only heats with its door shut, whoever left
            # it open. Closing it is what anybody would do before lighting it.
            if state.object(hob.id).is_open:
                return Intent("close", target=hob_id)
            return Intent("turn_on", target=hob_id)
        return None

    def _pot_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Fill the pot at the tap and stand it on a ring."""
        agent = state.agent(agent_id)
        pot_id = self._prop("pot")
        pot = self._item(state, pot_id)
        if pot is None:
            raise RuntimeError("cook_dinner pot disappeared")
        hob_id = self._prop("hob")
        if item_at_asset(state, pot_id, hob_id):
            return None

        tap_id = self._prop("tap")
        tap = state.entities[tap_id]
        if pot_id not in hands:
            step = self._stow_step(state, hands)
            if step is not None:
                return step
            step = open_step(state, state.parent(pot.id))
            if step is not None:
                return step
            return Intent("pickup", target=pot_id)

        if not LIQUID.has(pot):
            if not agent.faces(tap_id):
                return Intent("go_to", target=tap_id)
            if not POWERED.has(tap):
                return Intent("turn_on", target=tap_id)
            return Intent("fill", target=tap_id)

        # The tap is closed while the cook is still standing at it.
        if POWERED.has(tap) and agent.faces(tap_id):
            return Intent("turn_off", target=tap_id)
        if not agent.faces(hob_id):
            return Intent("go_to", target=hob_id)
        return Action("place", target=pot_id, position=self._ring(state, 0))

    def _fry_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Chicken out of its tray, halved on the board, and into a hot pan.

        Runs while the water is coming up, which is the whole point of two
        rings: the cook is not standing over the pot waiting for it.
        """
        agent = state.agent(agent_id)
        if len(self._fried) >= 2 * self._pieces:
            return None
        pan_id = self._prop("pan")
        pan = self._item(state, pan_id)
        hob_id = self._prop("hob")
        station = self._station(state)
        board_part = self._board_part(state)
        fry_part = self._fry_part(state)
        worktop = part_of_type(state, station, "top") if station else None
        if pan is None or board_part is None or fry_part is None or worktop is None:
            return None

        raw = self._raw_chicken(state, self._pieces)
        if raw:
            return self._prep_step(state, agent_id, hands, raw[0], board_part, station)

        # Greased and loaded beside the board, then carried to the ring. A
        # sweep needs both parts within one reach, and the hob is not where
        # the board is — so the pan comes to the meat rather than the other way
        # round, which is what a cook does anyway.
        if state.kids(board_part, ITEM):
            # On the worktop, not merely somewhere in the unit: a pan still in
            # the drawer under it is at the same asset and out of reach, and
            # greasing it would be poured at a closed drawer for ever.
            if state.parent(pan.id) != worktop:
                if pan_id not in hands:
                    step = self._stow_step(state, hands)
                    if step is not None:
                        return step
                    step = open_step(state, state.parent(pan.id))
                    if step is not None:
                        return step
                    return Intent("pickup", target=pan_id)
                if not agent.faces(station):
                    return Intent("go_to", target=station)
                return Action("place", target=pan_id, position=worktop)

            oil_id = self._prop("oil")
            if not COATED_STATE.has(pan):
                if oil_id not in hands:
                    step = self._stow_step(state, hands, keep="oil")
                    if step is not None:
                        return step
                    step = open_step(state, self._homes.get("oil"))
                    if step is not None:
                        return step
                    return Intent("pickup", target=oil_id)
                if not agent.faces(station):
                    return Intent("go_to", target=station)
                return Action("pour", target=pan_id)

            step = self._stow_step(state, hands)
            if step is not None:
                return step
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("sweep", target=board_part, position=fry_part)

        if not item_at_asset(state, pan_id, hob_id):
            if pan_id not in hands:
                step = self._stow_step(state, hands)
                if step is not None:
                    return step
                return Intent("pickup", target=pan_id)
            if not agent.faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("place", target=pan_id, position=self._ring(state, 1))
        return None

    def _prep_step(
        self,
        state: HouseWorld,
        agent_id: int,
        hands: list[int],
        piece_id: int,
        board_part: int,
        station: int,
    ) -> Action | Intent | None:
        """Get one piece onto the board and halve it."""
        agent = state.agent(agent_id)
        piece = self._item(state, piece_id)
        if piece is None:
            return None

        if state.parent(piece.id) != board_part:
            if piece_id not in hands:
                step = self._stow_step(state, hands)
                if step is not None:
                    return step
                # The fridge, then the tray inside it, in that order.
                step = open_step(state, state.parent(piece.id))
                if step is not None:
                    return step
                return Intent("pickup", target=piece_id)
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("place", target=piece_id, position=board_part)

        knife_id = self._prop("knife")
        if knife_id not in hands:
            step = self._stow_step(state, hands, keep="knife")
            if step is not None:
                return step
            step = open_step(state, self._homes.get("knife"))
            if step is not None:
                return step
            return Intent("pickup", target=knife_id)
        if not agent.faces(station):
            return Intent("go_to", target=station)
        return Action("cut", target=piece_id)

    def _heat_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """One switch lights both rings, so it goes off when both are done."""
        del hands
        hob_id = self._prop("hob")
        hob = self._asset(state, "hob")
        if not POWERED.has(hob):
            return None
        if not (self._boiled and len(self._fried) >= 2 * self._pieces):
            # Nothing to do but let it cook. `Temperature` will burn what is on
            # the heat eventually, which is what the deadline is for.
            return Action("wait")
        if not state.agent(agent_id).faces(hob_id):
            return Intent("go_to", target=hob_id)
        return Intent("turn_off", target=hob_id)

    def _tidy_step(self, state: HouseWorld, hands: list[int]) -> Action | Intent | None:
        """Tools back where they came from, pot back on the hob, tray binned."""
        for key in self.tool_keys:
            if self._prop(key) in hands:
                return self._put_back(state, key)

        # The empty tray is packaging, not crockery, so nobody clears it off a
        # shelf: the meat is lifted out of it and the cook never touches it
        # again. Picking it up is enough — `_bin_step` runs first and takes it
        # from there on the next tick.
        tray_id = self._prop("tray")
        tray = self._item(state, tray_id)
        if (
            tray is not None
            and self._is_empty(state, tray_id)
            and not item_inside(state, tray_id, self._prop("bin"))
        ):
            step = self._stow_step(state, hands)
            if step is not None:
                return step
            step = open_step(state, state.parent(tray.id))
            if step is not None:
                return step
            return Intent("pickup", target=tray_id)

        # Both stay on the rings they cooked on rather than going into a
        # cupboard: the food is still in them, and this is where whoever serves
        # will come looking. Somebody may already have carried one off to serve
        # from, which is why it is worth checking at all.
        hob_id = self._prop("hob")
        for key in ("pot", "pan"):
            vessel_id = self._prop(key)
            if item_at_asset(state, vessel_id, hob_id):
                continue
            if vessel_id not in hands:
                return Intent("pickup", target=vessel_id)
            if not state.agent(self._agent_id).faces(hob_id):
                return Intent("go_to", target=hob_id)
            return Action("place", target=vessel_id, position=hob_id)
        return None


class CookDinnerScenario(Scenario):
    name = "cook_dinner"
    description = (
        "Somebody cooks the household dinner: a pot is filled at the tap and "
        "set on the hob, a pack of rice is opened and poured into it and "
        "salted, chicken is taken out of its tray and halved on a board and "
        "fried in a greased pan on the next ring, and both are left standing "
        "on the hob for whoever serves them."
    )
    scenes = ("home",)
    actors = (Actor(("adult", PRESENT)),)
    repeats = -1
    gaps = (20 * 3_600,)
    props = (
        # Either a hob or the oven's cooktop: a small kitchen has no separate
        # stove, and both carry heated rings.
        Prop(
            key="hob",
            kind="asset",
            types=("stove", "oven"),
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="pot",
        ),
        Prop(
            key="tap",
            kind="asset",
            type="sink",
            rooms=KITCHEN_ROOMS,
            policy="require",
        ),
        Prop(
            key="fridge",
            kind="asset",
            type="fridge",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="tray",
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
            key="board",
            type="cutting-board",
            rooms=KITCHEN_ROOMS,
            assets=("countertop",),
        ),
        Prop(
            key="pot",
            type="pot",
            rooms=KITCHEN_ROOMS,
            assets=("countertop", "cabinet"),
            inside=None,
            lacks=(LIQUID, BOILED),
            states={TEMPERATURE: "room"},
        ),
        Prop(
            key="pan",
            type="pan",
            rooms=KITCHEN_ROOMS,
            assets=("countertop", "cabinet"),
            inside=None,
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
            key="salt",
            type="salt",
            rooms=KITCHEN_ROOMS,
            assets=("countertop", "cabinet"),
            inside=None,
        ),
        # Both foods come home sealed, so both are staged inside their
        # packaging rather than loose on a shelf.
        Prop(
            key="pack",
            type="rice_pack",
            rooms=KITCHEN_ROOMS,
            assets=("cabinet",),
            inside=None,
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        Prop(
            key="rice",
            types=("rice",),
            stowable_in="pack",
            lacks=(EDIBLE, BOILED),
        ),
        Prop(
            key="tray",
            type="chicken_tray",
            rooms=KITCHEN_ROOMS,
            assets=("fridge",),
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        Prop(
            key="chicken",
            types=("chicken_meat",),
            count=CHICKEN_COUNT,
            stowable_in="tray",
            lacks=(EDIBLE, SLICED, FRIED),
        ),
    )
    episodes = (CookDinnerEpisode,)
