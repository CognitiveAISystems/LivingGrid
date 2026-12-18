"""Cooking lunch: a tray of roast potatoes and meat, left out of the oven.

Bulk rather than piecemeal: a potato becomes eight wedges and a joint four pieces,
and the board is swept into the tray rather than carried a wedge at a time.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import OPEN
from livinggrid.household.transitions.food import EDIBLE, PEELABLE, PEELED, SEASONING, SLICED
from livinggrid.household.transitions.heat import BAKE, BAKED, COOKS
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

# A potato each at eight wedges apiece, and one joint cut in four however many
# sit down. Staging never refills the larder — the same one `cook_breakfast`
# keeps, restocked by the same `grocery_run`.
POTATO_COUNT = 4
MEAT_COUNT = 1
# What this cook produces, and therefore what standing cooked in the kitchen
# means lunch has already been made.
DISHES = ("potato", "pork_meat")
SPICES = ("salt", "paprika")


class CookLunchEpisode(CookingEpisode):
    name = "cook_lunch"
    WINDOW: ClassVar[tuple[time, time]] = (time(11, 30), time(12, 15))
    # Peeling and cutting, then twenty-five minutes of oven with the walking
    # between fridge, worktop and table on either side of it.
    timeout = 10_800
    tool_keys: ClassVar[tuple[str, ...]] = ("knife", "peeler", *SPICES)
    heat_key: ClassVar[str] = "oven"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._portions = 1
        self._baked: set[int] = set()
        self._seasoned: set[int] = set()

    def ready(self, state: HouseWorld) -> bool:
        # An exhausted larder leaves the routine unarmed rather than sending
        # the cook to an empty fridge: staging never refills it. A roast still
        # standing on the worktop is the other reason not to start.
        return (
            super().ready(state)
            and not waiting_food(state, DISHES)
            and len(self._stock(state, "potato")) >= len(residents_at_home(state))
            and bool(self._stock(state, "pack"))
        )

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        # A potato each, latched now: somebody leaving halfway through must not
        # shrink the roast already in the oven.
        self._portions = len(residents_at_home(state))
        # Re-bound each pass from the world: the staged stock was eaten days
        # ago and what is in the cupboard now came home in a shopping bag under
        # ids this episode never saw.
        self._restock(state, ("potato", "pack"))
        self.ctx.props["meat"] = self._packed(state, self._prop("pack"))
        # Read before anything is picked up: an item's parent becomes the hand the
        # moment it is, and this is where the tools have to go back.
        self._homes = {
            key: state.parent(self._prop(key)) for key in (*self.tool_keys, "tray")
        }

    def _asset(self, state: HouseWorld, key: str) -> Entity:
        entity = state.entities.get(self._prop(key))
        if kind(entity) != ASSET:
            raise RuntimeError(f"cook_lunch required asset {key!r} is missing")
        return entity

    def _raw(self, state: HouseWorld, key: str, count: int | None = None) -> list[int]:
        """The whole foods this run is cooking, not cut up yet.

        `count` limits the question to the first few of them, which is how the
        batch is sized to the household: the *first* two potatoes are lunch for
        two, and taking two off the front of what is left would work through
        the whole larder one potato at a time.
        """
        staged = self.ctx.props[key]
        return [
            item_id
            for item_id in (staged if count is None else staged[:count])
            if (item := self._item(state, item_id)) is not None
            and not SLICED.has(item)
        ]

    def _todo(self, state: HouseWorld) -> list[int]:
        """Everything this run still has to peel and cut, in order."""
        return self._raw(state, "potato", self._portions) + self._raw(state, "meat")

    def _bake_part(self, state: HouseWorld) -> int | None:
        return state.object(self._prop("tray")).part_with(COOKS, BAKE)

    def _on_tray(self, state: HouseWorld) -> list[Entity]:
        return state.kids(self._bake_part(state), ITEM)

    def _observe(self, state: HouseWorld) -> None:
        """Latch what this run has baked and seasoned, from its events.

        Progress cannot be read off the world: somebody may serve out of the
        tray while the cook is still putting the spices away, and a roast that
        was baked was baked whether or not it is still there to be counted.
        """
        for event in self.last_tick_events(state):
            if event.name == "baking":
                self._baked.update(item.id for item in state.object(event.args[0]).contents if BAKED.has(item))
            elif event.name == "sprinkling":
                self._seasoned.add(SEASONING.of(state.agent(event.args[0]).held_with(SEASONING)))

    def done(self, state: HouseWorld) -> bool:
        self._observe(state)
        oven = self._asset(state, "oven")
        # The roast is done, the oven is off and the tray is out of it, waiting
        # on the worktop for whoever serves.
        return (
            bool(self._baked)
            and not self._todo(state)
            and not POWERED.has(oven)
            and not state.object(oven.id).is_open
            and not self._empty_packs(state)
            and state.parent(self._prop("tray")) == self._homes.get("tray")
            and not state.agent(self._agent_id).held
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        self._observe(state)
        hands = state.agent(agent_id).held

        for step in (
            self._bin_step,
            self._gather_step,
            self._prep_step,
            self._sprinkle_step,
            self._bake_step,
        ):
            action = step(state, agent_id, hands)
            if action is not None:
                return action
        return self._tidy_step(state, hands)

    def _gather_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Bring the tray to the board before any cutting starts."""
        if not self._todo(state):
            return None  # prep is over; the tray's place is the oven now
        station = self._station(state)
        tray_id = self._prop("tray")
        worktop = part_of_type(state, station, "top") if station else None
        tray = self._item(state, tray_id)
        # On the worktop, not merely somewhere in the unit: a tray still in the
        # drawer under it is at the same asset and out of reach.
        if worktop is None or tray is None or state.parent(tray.id) == worktop:
            return None
        if tray_id not in hands:
            step = self._stow_step(state, hands)
            if step is not None:
                return step
            step = open_step(state, state.parent(tray.id))
            if step is not None:
                return step
            return Intent("pickup", target=tray_id)
        if not state.agent(agent_id).faces(station):
            return Intent("go_to", target=station)
        return Action(
            "place",
            target=tray_id,
            position=worktop,
        )

    def _prep_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Peel, cut and sweep each whole food onto the tray, one at a time."""
        agent = state.agent(agent_id)
        raw = self._todo(state)
        board_part = self._board_part(state)
        bake_part = self._bake_part(state)
        station = self._station(state)
        if not raw or board_part is None or bake_part is None or station is None:
            return None

        # The board is cleared between items rather than at the end: eight
        # wedges and the next whole potato do not fit on it at once, and
        # `Slice` needs room for every piece before it will cut anything.
        if any(SLICED.has(item) for item in state.kids(board_part, ITEM)):
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("sweep", target=board_part, position=bake_part)

        food_id = raw[0]
        food = self._item(state, food_id)
        if food is None:
            return None

        if state.parent(food.id) != board_part:
            if food_id not in hands:
                step = self._stow_step(state, hands)
                if step is not None:
                    return step
                # The fridge, and for meat the pack inside it, in that order.
                step = open_step(state, state.parent(food.id))
                if step is not None:
                    return step
                return Intent("pickup", target=food_id)
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("place", target=food_id, position=board_part)

        if PEELABLE.has(food) and not PEELED.has(food):
            return self._tool_step(state, agent_id, hands, "peeler", "peel", food_id)
        return self._tool_step(state, agent_id, hands, "knife", "slice", food_id)

    def _tool_step(
        self,
        state: HouseWorld,
        agent_id: int,
        hands: list[int],
        tool_key: str,
        verb: str,
        target: int,
    ) -> Action | Intent | None:
        """Fetch the right tool, stand at the board, and use it."""
        tool_id = self._prop(tool_key)
        station = self._station(state)
        if tool_id not in hands:
            step = self._stow_step(state, hands, keep=tool_key)
            if step is not None:
                return step
            step = open_step(state, self._homes.get(tool_key))
            if step is not None:
                return step
            return Intent("pickup", target=tool_id)
        if station is not None and not state.agent(agent_id).faces(station):
            return Intent("go_to", target=station)
        return Action(verb, target=target)

    def _sprinkle_step(
        self, state: HouseWorld, agent_id: int, hands: list[int]
    ) -> Action | Intent | None:
        """Everything cut up goes on the tray, then salt and paprika over it."""
        agent = state.agent(agent_id)
        board_part = self._board_part(state)
        bake_part = self._bake_part(state)
        station = self._station(state)
        if board_part is None or bake_part is None or station is None:
            return None

        if state.kids(board_part, ITEM):
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("sweep", target=board_part, position=bake_part)

        for spice in SPICES:
            if spice in self._seasoned:
                continue
            if self._prop(spice) not in hands:
                step = self._stow_step(state, hands, keep=spice)
                if step is not None:
                    return step
                step = open_step(state, self._homes.get(spice))
                if step is not None:
                    return step
                return Intent("pickup", target=self._prop(spice))
            if not agent.faces(station):
                return Intent("go_to", target=station)
            return Action("sprinkle", target=bake_part)
        return None

    def _bake_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Tray into the oven, door shut, heat on until everything is done."""
        agent = state.agent(agent_id)
        oven_id = self._prop("oven")
        oven = self._asset(state, "oven")
        tray_id = self._prop("tray")
        shelf = part_of_type(state, oven_id, "shelf")

        if len(self._baked) >= len(self._on_tray(state)) and self._baked:
            # Off the moment it is done: `Temperature` ruins the roast twenty
            # minutes after it came up to heat, and cutting the power clears
            # that clock.
            if POWERED.has(oven):
                return Intent("turn_off", target=oven_id)
            return None

        if not item_at_asset(state, tray_id, oven_id):
            if tray_id not in hands:
                return self._stow_step(state, hands) or Intent("pickup", target=tray_id)
            if not agent.faces(oven_id):
                return Intent("go_to", target=oven_id)
            if state.object(oven.id).closed:
                return Intent("open", target=oven_id)
            return Action("place", target=tray_id, position=shelf)

        if state.object(oven.id).is_open:
            return Intent("close", target=oven_id)
        if not POWERED.has(oven):
            if not agent.faces(oven_id):
                return Intent("go_to", target=oven_id)
            return Intent("turn_on", target=oven_id)
        return Action("wait")

    def _tidy_step(self, state: HouseWorld, hands: list[int]) -> Action | Intent | None:
        """Tools back where they came from, and the wrapper off the shelf."""
        for key in self.tool_keys:
            if self._prop(key) in hands:
                return self._put_back(state, key)

        # The joint is lifted out of its pack and the wrapper left lying on the
        # fridge shelf, because nothing ever puts the cook's hand on it.
        # Picking it up is enough: `_bin_step` runs first and takes it from
        # there on the next tick.
        empty = self._empty_packs(state)
        if empty:
            pack = state.entities[empty[0]]
            step = open_step(state, state.parent(pack.id))
            if step is not None:
                return step
            return Intent("pickup", target=empty[0])

        # The tray comes out of the oven and onto the worktop, which is where
        # whoever serves the roast will look for it.
        tray_id = self._prop("tray")
        if state.parent(tray_id) != self._homes.get("tray"):
            if tray_id not in hands:
                tray = self._item(state, tray_id)
                step = open_step(state, state.parent(tray.id) if tray else None)
                if step is not None:
                    return step
                return Intent("pickup", target=tray_id)
            return self._put_back(state, "tray")

        # The door the tray came out of gets shut. In a kitchen with no
        # separate stove the oven's rings are the hob, and they only heat with
        # it closed — so an open door here is the next cook's breakfast raw in
        # the pan.
        oven_id = self._prop("oven")
        if state.object(self._asset(state, "oven").id).is_open:
            if not state.agent(self._agent_id).faces(oven_id):
                return Intent("go_to", target=oven_id)
            return Intent("close", target=oven_id)
        return None

    def _empty_packs(self, state: HouseWorld) -> list[int]:
        """Wrappers this run has emptied and not thrown away yet."""
        bin_id = self._prop("bin")
        return [
            pack_id
            for pack_id in self.ctx.props["pack"]
            if pack_id in state.entities
            and not any(
                state.children.get(part_id, ())
                for part_id in state.children.get(pack_id, ())
            )
            and not item_inside(state, pack_id, bin_id)
        ]

    def _bin_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """Empty packaging goes in the bin before anything else is picked up."""
        rubbish = next(
            (pack_id for pack_id in self._empty_packs(state) if pack_id in hands),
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


class CookLunchScenario(Scenario):
    name = "cook_lunch"
    description = (
        "Somebody cooks the household a roast: potatoes are peeled on a board "
        "and cut into wedges, a joint is taken out of its pack and cut "
        "into pieces, everything is swept onto a baking tray and seasoned with "
        "salt and paprika, the tray goes into the oven, and when it is done it "
        "comes back out onto the worktop."
    )
    scenes = ("home",)
    actors = (Actor(("adult", PRESENT)),)
    repeats = -1
    gaps = (20 * 3_600,)
    props = (
        # The oven cavity, not the cooktop: a tray bakes behind a shut door.
        Prop(
            key="oven",
            kind="asset",
            type="oven",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="tray",
        ),
        # Root vegetables keep in the cupboard, not the fridge. A lived-in
        # cupboard is already full, so the claim asks modestly and lets staging
        # raise the shelf for the rest.
        Prop(
            key="larder",
            kind="asset",
            type="cabinet",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="potato",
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
            key="tray",
            type="tray",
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
            key="peeler",
            type="peeler",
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
        Prop(
            key="paprika",
            type="paprika",
            rooms=KITCHEN_ROOMS,
            assets=("cabinet",),
            inside=None,
        ),
        Prop(
            key="potato",
            type="potato",
            count=POTATO_COUNT,
            rooms=KITCHEN_ROOMS,
            assets=("cabinet",),
            lacks=(EDIBLE, PEELED, SLICED, BAKED),
        ),
        # Meat comes home sealed, so it is staged inside the pack rather than
        # loose on the shelf.
        Prop(
            key="pack",
            type="pork_pack",
            count=MEAT_COUNT,
            rooms=KITCHEN_ROOMS,
            assets=("fridge",),
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        # Named rather than inferred from the pack's allow-list: one base type
        # of packaging holds every variety, so what is in this one has to be
        # said.
        Prop(
            key="meat",
            types=("pork_meat",),
            count=MEAT_COUNT,
            stowable_in="pack",
            lacks=(EDIBLE, SLICED, BAKED),
        ),
    )
    episodes = (CookLunchEpisode,)
