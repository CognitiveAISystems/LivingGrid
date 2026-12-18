"""Laying one portion: a clean plate, a helping of what was cooked, on the table.

One episode is one portion, so the household size decides how many passes run. A
portion is a ladleful of anything `loose` plus a share of each kind of piece.

The pot travels to the table and back in the same pass: filling needs source and
plate within one reach, and a plate cannot be held while it is filled because
`Perception` does not see into hands, so the two have to meet on a part.
"""

from __future__ import annotations

from random import Random

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LID, LOCKED, OPEN
from livinggrid.household.transitions.cleaning import DIRTY
from livinggrid.household.transitions.liquids import LOOSE

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .meal import MEAL_WINDOWS, laid_plates, plated_food, taken_settings
from livinggrid.living.queries import (
    DINING_TABLE_PROP,
    KITCHEN_ROOMS,
    item_at_asset,
    open_step,
    part_of_type,
    residents_at_home,
    standing_on,
    still_cooking,
    waiting_food,
)

# One portion out of however many are still to be laid. The hand divides a heap
# into halves, thirds and quarters and no finer, so a household larger than four
# takes quarters and the last plates take what is left — which is what happens
# at a real table too.
SHARE_FOR = {1: "all", 2: "half", 3: "third"}


class ServePortionEpisode(Episode):
    name = "serve_portion"
    # Laying the table is the first half of the sitting and inherits its rank:
    # a portion laid after the window has shut is one nobody eats. No window of
    # its own, so nothing to reserve — it arms as soon as the pot comes off the
    # hob and outranks what the household would otherwise be doing.
    priority = Priority.BODY
    # Fetching a plate, walking a pot in from the kitchen and back, and a
    # ladleful and a sweep in between.
    timeout = 2_400

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._plate = None
        self._menu: tuple[str, ...] = ()
        self._share = "all"
        self._homes: dict[int, int | None] = {}

    def _clean_plates(self, state: HouseWorld) -> list[int]:
        """Clean plates somebody could actually get at.

        A plate in a dishwasher mid-cycle is the cleanest thing in the house
        and completely out of reach: the door stays locked until the wash ends,
        and a server who picked that one would stand in front of it opening
        nothing until the episode timed out.
        """
        return [
            plate_id
            for plate_id in self.prop_candidates(state, "plate")
            if (appliance := state.entities.get(standing_on(state, plate_id))) is None
            or not LOCKED.has(state.object(appliance.id).bearer(LOCKED))
        ]

    def ready(self, state: HouseWorld) -> bool:
        # A portion is laid for somebody who is home and has no place setting
        # yet, in the window they would come to the table in. Outside that the
        # food waits where the cook left it. Nobody lays the table while the
        # oven is still on: the place settings would fill up with yesterday's
        # leftovers and the dish still baking would have nowhere left to go.
        return (
            super().ready(state)
            and any(state.outdoors.within(window) for window in MEAL_WINDOWS)
            and bool(waiting_food(state))
            and not still_cooking(state)
            and bool(self._clean_plates(state))
            and len(taken_settings(state, self._prop("table"))) < len(residents_at_home(state))
        )

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        plates = self._clean_plates(state)
        self._plate = plates[0] if plates else self._prop("plate")
        # The menu is fixed here rather than read each tick: the tray empties as
        # the portion is built, and a dish that has run out is not a dish this
        # portion never had.
        self._menu = tuple(sorted(self._servable(state)))
        due = len(residents_at_home(state)) - len(laid_plates(state, self._prop("table")))
        self._share = SHARE_FOR.get(max(due, 1), "quarter")
        # Where everything this run may carry to the table has to go back to.
        # an item's parent becomes the hand the moment something is picked up.
        ladle_id = self._prop("ladle")
        self._homes = {ladle_id: state.parent(ladle_id)}
        for item_id in waiting_food(state):
            holder = self._holder(state, item_id)
            if kind(holder) == ITEM and holder.id not in self._homes:
                self._homes[holder.id] = state.parent(holder.id)

    def _servable(self, state: HouseWorld) -> set[int]:
        """The kinds of cooked food this plate would actually take.

        A dish the crockery refuses is a dish nobody can serve: `sweep` and
        `scoop` both check the destination's allow-list, so chasing one would
        be an action that never applies.
        """
        top = self._plate_top(state)
        return {
            item.name
            for item_id in waiting_food(state)
            if kind(item := state.entities.get(item_id)) == ITEM
            and top is not None
            and state.part(top).accepts(item.name)
        }

    def _plate_top(self, state: HouseWorld) -> int | None:
        return part_of_type(state, self._plate, "top")

    def _holder(self, state: HouseWorld, item_id: int):
        """What the food is standing in: cookware, or an asset."""
        item = state.entities.get(item_id)
        part = state.entities.get(state.parent(item.id)) if kind(item) == ITEM else None
        if kind(part) != PART or state.parent(part.id) is None:
            return None
        return state.entities.get(state.parent(part.id))

    def _next_food(self, state: HouseWorld) -> int | None:
        """The next cooked thing this portion is still short of.

        A slice already in a hand comes first. `waiting_food` cannot see it —
        what is carried rests on no part — so a server who fetched one and
        then looked again would find the dish missing, walk off after the next
        one, and end up with both hands full and nothing it can pick up.

        A substance comes last, for the same reason from the other end: the
        ladle is fetched once, at a point where nothing else has to be carried,
        and goes straight home afterwards.
        """
        served = {
            item.name
            for item_id in plated_food(state, self._plate)
            if kind(item := state.entities.get(item_id)) == ITEM
        }

        def wanted(item_id: int) -> bool:
            item = state.entities.get(item_id)
            return kind(item) == ITEM and item.name in self._menu and item.name not in served

        carried = next(
            (
                item_id
                for item_id in state.agent(self._agent_id).held
                if wanted(item_id)
            ),
            None,
        )
        if carried is not None:
            return carried
        candidates = [item_id for item_id in waiting_food(state) if wanted(item_id)]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda item_id: (
                LOOSE.has(state.entities[item_id]),
                item_id,
            ),
        )

    def _stranded(self, state: HouseWorld) -> list[int]:
        """What this run carried to the table and has not taken back yet."""
        return sorted(
            item_id
            for item_id, home in self._homes.items()
            if home is not None
            and item_id in state.entities
            and state.parent(item_id) != home
        )

    def _left_open(self, state: HouseWorld) -> list[int]:
        """What this run opened and has not shut yet, innermost first.

        A drawer inside a cupboard goes out of reach the moment the cupboard is
        shut, so shutting the cupboard first means opening it again to get at
        the drawer, and the two swing back and forth until the episode times out.
        A drawer opens itself, a cupboard by its lid, so the lids come last.
        """
        opened = {event.args[1].target for event in self.trace if event.name == "opening" and event.args[0] == self._agent_id}
        still_open = [lid for lid in opened if lid in state.entities and OPEN.has(state.entities[lid])]
        return sorted(still_open, key=lambda lid: (state.entities[lid].name == LID, lid))

    def done(self, state: HouseWorld) -> bool:
        return (
            item_at_asset(state, self._plate, self._prop("table"))
            and self._next_food(state) is None
            and not self._stranded(state)
            and not self._left_open(state)
            and not state.agent(self._agent_id).held
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        hands = state.agent(agent_id).held

        step = self._lay_step(state, agent_id, hands)
        if step is not None:
            return step
        food_id = self._next_food(state)
        if food_id is not None:
            return self._helping_step(state, agent_id, hands, food_id)
        step = self._return_step(state, hands)
        if step is not None:
            return step
        # A dishwasher left ajar is a container nobody can be asked to open.
        left_open = self._left_open(state)
        return Intent("close", target=left_open[0]) if left_open else None

    def _lay_step(self, state: HouseWorld, agent_id: int, hands: list[int]) -> Action | Intent | None:
        """The place setting goes down before anything is served onto it."""
        table_id = self._prop("table")
        if item_at_asset(state, self._plate, table_id):
            return None
        if self._plate not in hands:
            plate = state.entities.get(self._plate)
            step = open_step(state, state.parent(plate.id) if kind(plate) == ITEM else None)
            if step is not None:
                return step
            return Intent("pickup", target=self._plate)
        if not state.agent(agent_id).faces(table_id):
            return Intent("go_to", target=table_id)
        return Action("place", target=self._plate, position=table_id)

    def _helping_step(
        self, state: HouseWorld, agent_id: int, hands: list[int], food_id: int
    ) -> Action | Intent | None:
        """One helping of one dish onto the plate, however that dish moves."""
        agent = state.agent(agent_id)
        table_id = self._prop("table")
        food = state.entities.get(food_id)
        if kind(food) != ITEM:
            return None
        holder = self._holder(state, food_id)

        if kind(holder) != ITEM:
            # Nothing carries a toaster to the table, so a slice comes over in
            # a hand — which is one piece, and one piece is one portion of it.
            if food_id not in hands:
                # Widened past `open_step`'s own return: the same name later holds
                # a fetch or a ladle step, either of which can be an Action.
                step: Action | Intent | None = open_step(state, state.parent(food.id))
                if step is not None:
                    return step
                return Intent("pickup", target=food_id)
            if not agent.faces(table_id):
                return Intent("go_to", target=table_id)
            return Action(
                "place",
                target=food_id,
                position=self._plate_top(state),
            )

        step = self._fetch_step(state, agent_id, hands, holder.id)
        if step is not None:
            return step
        loose = LOOSE.has(food)
        if loose:
            # The ladle is fetched before standing at the table rather than
            # after: walking off to a drawer and then being told to come back
            # is a loop, not an errand.
            step = self._ladle_step(state, hands)
            if step is not None:
                return step
        if not agent.faces(table_id):
            return Intent("go_to", target=table_id)
        if loose:
            return Action("scoop", target=food_id, position=self._plate_top(state))
        return Action(
            "sweep",
            target=state.parent(food.id),
            position=self._plate_top(state),
            share=self._share,
            item_type=food.name,
        )

    def _fetch_step(
        self, state: HouseWorld, agent_id: int, hands: list[int], holder_id: int
    ) -> Action | Intent | None:
        """Bring the cookware to the table, where the plate is."""
        table_id = self._prop("table")
        if item_at_asset(state, holder_id, table_id):
            return None
        if holder_id not in hands:
            holder = state.entities.get(holder_id)
            step = open_step(state, state.parent(holder.id) if kind(holder) == ITEM else None)
            if step is not None:
                return step
            return Intent("pickup", target=holder_id)
        if not state.agent(agent_id).faces(table_id):
            return Intent("go_to", target=table_id)
        return Action("place", target=holder_id, position=table_id)

    def _ladle_step(self, state: HouseWorld, hands: list[int]) -> Action | Intent | None:
        """A substance is served with a ladle or not at all."""
        ladle_id = self._prop("ladle")
        if ladle_id in hands:
            return None
        step = open_step(state, self._homes.get(ladle_id))
        return step if step is not None else Intent("pickup", target=ladle_id)

    def _return_step(self, state: HouseWorld, hands: list[int]) -> Action | Intent | None:
        """The pot back on the hob and the ladle back in its drawer."""
        stranded = self._stranded(state)
        if not stranded:
            return None
        # What is already in a hand goes back first, and it is named: a server
        # walks home holding the ladle and the pan, and `place` left to choose
        # for itself would try to stand the ladle on a burner.
        item_id = next((i for i in stranded if i in hands), stranded[0])
        if item_id not in hands:
            return Intent("pickup", target=item_id)
        home = self._homes[item_id]
        step = open_step(state, home)
        if step is not None:
            return step
        return Intent("place", target=home, item=item_id)


class ServePortionScenario(Scenario):
    name = "serve_portion"
    description = (
        "Somebody serves one portion of what has been cooked: a clean plate "
        "goes on the dining table, the pot or the pan is carried over from the "
        "kitchen, a ladleful of rice and a share of the meat go onto the plate, "
        "and the cookware is taken back."
    )
    scenes = ("home",)
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (0,)
    props = (
        DINING_TABLE_PROP,
        # The household's crockery, not this routine's: whichever plate is clean
        # when the episode starts is the one that gets laid, and it comes back
        # into circulation through the dishwasher and `put_away_dishes`.
        Prop(
            key="plate",
            type="plate",
            rooms=KITCHEN_ROOMS,
            assets=("cabinet", "countertop"),
            inside=None,
            lacks=(DIRTY,),
        ),
        Prop(
            key="ladle",
            type="ladle",
            rooms=KITCHEN_ROOMS,
            assets=("countertop", "cabinet"),
            inside=None,
        ),
    )
    episodes = (ServePortionEpisode,)
