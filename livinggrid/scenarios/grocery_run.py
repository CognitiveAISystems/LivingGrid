"""The grocery run: the larder restocked from the shelf outside the house.

Every other household routine only drains the supplies, so without this one a
scene fries its last egg and never cooks breakfast again. The shop is a shelf
standing on the open ground outside, which is what makes the trip an ordinary
walk rather than a new mechanic — and why it costs twenty minutes of standing
there rather than the seconds it takes to lift four eggs off a shelf.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import OPEN
from livinggrid.household.transitions.food import CRACKED, EDIBLE, PEELED, SLICED
from livinggrid.household.transitions.heat import BAKED, FRIED, TOASTED, USED
from livinggrid.household.transitions.liquids import BOILED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .cooking.cook_breakfast import EGG_COUNT, LOAF_COUNT
from .cooking.cook_dinner import CHICKEN_COUNT
from .cooking.cook_lunch import MEAT_COUNT, POTATO_COUNT
from livinggrid.living.queries import KITCHEN_ROOMS, at_home, open_step, part_of_type, residents_at_home
from .take_out_trash import SPARE_BAGS
from .tea_break import TEABAG_COUNT

SHOPPING_ACTIVITY = "shopping"
# Where the shopping is put away. Order matters only in that the first store
# whose shelf accepts a type is the one it goes in, which is how eggs reach the
# fridge and potatoes the cupboard without a destination written down per food.
STORES = ("fridge", "larder", "counter")
# What a trip brings home: a full basket is a restocked larder and nothing
# more, so the counts are taken from the routines that consume them rather than
# written down a second time here and left to drift.
BASKET = {
    "egg": EGG_COUNT,
    "bread": LOAF_COUNT,
    "potato": POTATO_COUNT,
    "meat-pack": MEAT_COUNT,
    "rice-pack": 1,
    "chicken-tray": 1,
    "teabag": TEABAG_COUNT,
    "liners": SPARE_BAGS,
}
# How low each may run before the trip is worth making. A household shops when
# something has actually run out, not whenever a shelf is less than full, so
# these are the amounts the routines that consume them refuse to start without.
# `None` means one per resident at home, which is how the cooks size a meal.
REORDER: dict[str, int | None] = {
    "egg": None,
    "potato": None,
    "bread": 1,
    "meat-pack": 1,
    "rice-pack": 1,
    "chicken-tray": 1,
    "teabag": 2,
    "liners": 2,
}


class GroceryRunEpisode(Episode):
    name = "grocery_run"
    WINDOW: ClassVar[tuple[time, time]] = (time(10), time(18))
    # Twenty minutes at the shelf, a walk each way, and a bagful carried home
    # and put away an item at a time.
    timeout = 5_400
    priority = Priority.CHORE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._list: list[str] = []
        self._bag = None
        self._bag_home: int | None = None

    def _stocked(self, state: HouseWorld, key: str) -> tuple[list[int], list[int]]:
        """What the house holds of this good, and what the shelf still has.

        What the house owns is everything of that kind standing in a room; the
        shelf belongs to none, so its goods never read as supply.
        """
        candidates = self.prop_candidates(state, key)
        home = at_home(state, candidates)
        return home, [item_id for item_id in candidates if item_id not in home]

    def _run_out(self, state: HouseWorld) -> bool:
        """Whether anything has dropped to its reorder point, which is the trip."""
        residents = len(residents_at_home(state))
        for key, reorder in REORDER.items():
            home, on_shelf = self._stocked(state, key)
            if on_shelf and len(home) < (residents if reorder is None else reorder):
                return True
        return False

    def _shopping_list(self, state: HouseWorld) -> list[str]:
        """Everything below a full basket, not only what ran out.

        One trip tops the whole larder up, which is what keeps a household of
        four from walking to the shop again the moment the next dish empties
        the next jar.
        """
        wanted: list[int] = []
        for key, full in BASKET.items():
            home, on_shelf = self._stocked(state, key)
            wanted += on_shelf[: max(full - len(home), 0)]
        return wanted

    def ready(self, state: HouseWorld) -> bool:
        # Nothing has run out, no trip. The shop is finite, so a shelf that has
        # been cleared leaves the routine unarmed rather than sending somebody
        # out for eggs that are not there.
        return super().ready(state) and self._run_out(state)

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        # The list is written before leaving: the larder does not change while
        # its owner is out, and re-reading it each tick would have the shopper
        # reconsider at every step.
        self._list = self._shopping_list(state)
        self._bag = self._prop("bag")
        self._bag_home = state.parent(self._bag)

    def _bag_part(self, state: HouseWorld) -> int | None:
        return part_of_type(state, self._bag, "inside")

    def _in_bag(self, state: HouseWorld) -> list[int]:
        return [item.id for item in state.kids(self._bag_part(state), ITEM)]

    def _unbought(self, state: HouseWorld) -> list[int]:
        """Shopping still on the shelf: not in the bag and not put away yet."""
        carried = set(self._in_bag(state)) | set(state.agent(self._agent_id).held)
        return [
            item_id
            for item_id in self._list
            if item_id not in carried and not at_home(state, [item_id])
        ]

    def _store_for(self, state: HouseWorld, item_id: int) -> tuple[time, time] | None:
        """The first kitchen store whose shelf will take this, and that shelf."""
        item = state.entities.get(item_id)
        if item is None:
            return None
        for key in STORES:
            store_id = self._prop(key)
            for part_id in state.children.get(store_id, ()):
                if kind(state.entities.get(part_id)) == PART and (
                    state.part(part_id).accepts(item.name)
                ):
                    return store_id, part_id
        return None

    def done(self, state: HouseWorld) -> bool:
        return (
            self.did(SHOPPING_ACTIVITY)
            and not self._unbought(state)
            and not self._in_bag(state)
            and not state.agent(self._agent_id).held
            and state.parent(self._bag) == self._bag_home
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        hands = state.agent(agent_id).held
        shop_id = self._prop("shop")

        if not self.did(SHOPPING_ACTIVITY):
            step = self._fetch_bag_step(state, agent_id, hands)
            if step is not None:
                return step
            if not state.agent(agent_id).faces(shop_id):
                return Intent("go_to", target=shop_id)
            return Intent("use", target=shop_id)

        unbought = self._unbought(state)
        if unbought:
            return self._load_step(state, agent_id, hands, unbought[0])
        return self._put_away_step(state, agent_id, hands)

    def _fetch_bag_step(
        self, state: HouseWorld, agent_id: int, hands: list[int]
    ) -> Action | Intent | None:
        """Nothing happens until the open bag is in hand.

        Opened where it stands, before it is lifted, and it stays open all the
        way to the shelf: a hand holding the bag has none left to work its
        fastening.
        """
        if self._bag in hands:
            return None
        # On the way home the bag is carried; only an unstarted trip fetches it.
        if self.did(SHOPPING_ACTIVITY):
            return None
        step = open_step(state, state.parent(self._bag))
        if step is not None:
            return step
        step = open_step(state, self._bag_part(state))
        if step is not None:
            return step
        return Intent("pickup", target=self._bag)

    def _load_step(
        self, state: HouseWorld, agent_id: int, hands: list[int], item_id: int
    ) -> Action | Intent | None:
        """One item off the shelf and into the bag.

        The bag is stood on the shelf to be filled: two hands cannot hold it
        open and lift the shopping into it at the same time.
        """
        shop_id = self._prop("shop")
        if not state.agent(agent_id).faces(shop_id):
            return Intent("go_to", target=shop_id)
        if self._bag in hands:
            return Action(
                "place",
                target=self._bag,
                position=part_of_type(state, shop_id, "stock"),
            )
        # Whatever is already in hand goes in before the next thing is lifted:
        # two hands full is a shopper who cannot reach for the fourth egg.
        if any(held != self._bag for held in hands):
            return Intent("place", target=self._bag)
        return Intent("pickup", target=item_id)

    def _put_away_step(
        self, state: HouseWorld, agent_id: int, hands: list[int]
    ) -> Action | Intent | None:
        """The shopping out of the bag and onto the shelf that takes it.

        Unloaded from the hand that carried it home, one item at a time, and
        the empty bag goes back in its cupboard last.
        """
        agent = state.agent(agent_id)
        for item_id in [*hands, *self._in_bag(state)]:
            if item_id == self._bag:
                continue
            store = self._store_for(state, item_id)
            if store is None:
                continue
            store_id, part_id = store
            if item_id not in hands:
                return Intent("pickup", target=item_id)
            if not agent.faces(store_id):
                return Intent("go_to", target=store_id)
            step = open_step(state, part_id)
            if step is not None:
                return step
            return Action("place", target=item_id, position=part_id)

        if self._bag_home is not None and state.parent(self._bag) != self._bag_home:
            if self._bag not in hands:
                return Intent("pickup", target=self._bag)
            cupboard_id = state.parent(self._bag_home)
            if not agent.faces(cupboard_id):
                return Intent("go_to", target=cupboard_id)
            step = open_step(state, self._bag_home)
            if step is not None:
                return step
            return Action("place", target=self._bag, position=self._bag_home)
        return None


class GroceryRunScenario(Scenario):
    name = "grocery_run"
    description = (
        "Somebody takes a bag to the shop shelf outside, spends twenty minutes "
        "there, carries the shopping home and puts it away in the fridge and "
        "the cupboards."
    )
    scenes = ("home",)
    actors = (Actor(("adult", PRESENT)),)
    repeats = -1
    # One trip a day at most, and one for the whole house: the shopping is not
    # done again by the next person to be free because the larder dipped an
    # hour later.
    gaps = (20 * 3_600,)
    shared_gap = True
    props = (
        # The shelf belongs to no room, so none is asked for: it stands on the
        # ground outside, where `place_outdoor_assets` put it.
        Prop(
            key="shop",
            kind="asset",
            type="shop-shelf",
            policy="require",
        ),
        Prop(
            key="fridge",
            kind="asset",
            type="fridge",
            rooms=KITCHEN_ROOMS,
            policy="require",
        ),
        Prop(
            key="larder",
            kind="asset",
            type="cabinet",
            rooms=KITCHEN_ROOMS,
            policy="require",
        ),
        Prop(
            key="counter",
            kind="asset",
            type="countertop",
            rooms=KITCHEN_ROOMS,
            policy="require",
        ),
        Prop(
            key="bag",
            type="grocery_bag",
            rooms=KITCHEN_ROOMS,
            assets=("cabinet",),
            inside=None,
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        # The shop's own stock: spawned on the shelf, named by no room, and
        # therefore never counted as anything the household already owns.
        Prop(
            key="egg",
            type="egg",
            count=BASKET["egg"],
            assets=("shop-shelf",),
            lacks=(EDIBLE, CRACKED, FRIED),
            policy="always_spawn",
        ),
        Prop(
            key="bread",
            type="bread",
            count=BASKET["bread"],
            assets=("shop-shelf",),
            lacks=(EDIBLE, SLICED, TOASTED),
            policy="always_spawn",
        ),
        Prop(
            key="potato",
            type="potato",
            count=BASKET["potato"],
            assets=("shop-shelf",),
            lacks=(EDIBLE, PEELED, SLICED, BAKED),
            policy="always_spawn",
        ),
        Prop(
            key="meat-pack",
            type="pork_pack",
            count=BASKET["meat-pack"],
            assets=("shop-shelf",),
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        Prop(
            key="meat",
            types=("pork_meat",),
            count=BASKET["meat-pack"],
            stowable_in="meat-pack",
            lacks=(EDIBLE, SLICED, BAKED),
        ),
        Prop(
            key="rice-pack",
            type="rice_pack",
            count=BASKET["rice-pack"],
            assets=("shop-shelf",),
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        Prop(
            key="rice",
            types=("rice",),
            stowable_in="rice-pack",
            lacks=(EDIBLE, BOILED),
        ),
        Prop(
            key="chicken-tray",
            type="chicken_tray",
            count=BASKET["chicken-tray"],
            assets=("shop-shelf",),
            lacks=(OPEN,),
            policy="always_spawn",
        ),
        Prop(
            key="chicken",
            types=("chicken_meat",),
            count=CHICKEN_COUNT,
            stowable_in="chicken-tray",
            lacks=(EDIBLE, SLICED, FRIED),
        ),
        Prop(
            key="teabag",
            type="teabag",
            count=BASKET["teabag"],
            assets=("shop-shelf",),
            lacks=(USED,),
            policy="always_spawn",
        ),
        Prop(
            key="liners",
            type="trash-bag",
            count=BASKET["liners"],
            assets=("shop-shelf",),
            policy="always_spawn",
        ),
    )
    episodes = (GroceryRunEpisode,)
