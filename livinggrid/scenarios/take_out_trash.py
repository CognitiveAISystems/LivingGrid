"""Taking the rubbish out: the full bag leaves, a clean one takes its place.

The bin is lined, so one trip carries the whole bag out to the kerbside bin
instead of thirteen carrying the rubbish a teabag at a time. Relining is the last
step: an unlined bin gets filled directly and can never be emptied again.
"""

from __future__ import annotations

from random import Random

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import bin_liner, item_inside, open_step

KITCHEN_ROOMS = ("kitchen",)
# A full bag rather than a bag with something in it. A household throws out
# eight things in a day or two, so the bin goes out about as often as a real
# one; at half this the big house made the trip twice in one afternoon.
TRASH_THRESHOLD = 8
# How long the kerb costs, beyond walking there. The duration itself belongs to
# the world's activity table, not here.
BINNING_ACTIVITY = "binning"
# Clean liners in the cupboard. Finite like every other supply in the house:
# when they run out the routine stops arming, which is one of the shortfalls
# `grocery_run` answers.
SPARE_BAGS = 6


class TakeOutTrashEpisode(Episode):
    name = "take_out_trash"
    # No window beyond the default waking hours: the bin is emptied when it is
    # full, not at an hour of the day.
    timeout = 1_800
    priority = Priority.CHORE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._sack = None

    def _bags(self) -> tuple[int, ...]:
        """Every bag this household owns, lining the bin or waiting clean.

        Which is which changes with every run — the liner leaves and a spare
        takes its place — so the roles are read off the world, never off the
        prop key that spawned them.
        """
        return tuple(self.ctx.props["liner"]) + tuple(self.ctx.props["spares"])

    def _rubbish(self, state: HouseWorld, bag_id: int | None) -> list[int]:
        if bag_id is None:
            return []
        return [
            item.id
            for part_id in state.children.get(bag_id, ())
            for item in state.kids(part_id, ITEM)
        ]

    def _clean_bag(self, state: HouseWorld) -> int | None:
        """A bag still folded in the cupboard: empty and in neither bin."""
        bin_id, kerb_id = self._prop("bin"), self._prop("kerb")
        return next(
            (
                bag_id
                for bag_id in self._bags()
                if bag_id in state.entities
                and not self._rubbish(state, bag_id)
                and not item_inside(state, bag_id, bin_id)
                and not item_inside(state, bag_id, kerb_id)
            ),
            None,
        )

    def ready(self, state: HouseWorld) -> bool:
        return (
            super().ready(state)
            and len(self._rubbish(state, bin_liner(state, self._prop("bin")))) >= TRASH_THRESHOLD
            and self._clean_bag(state) is not None
        )

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        # Latched, because the moment the full bag is in the kerbside bin the
        # bin's liner is the clean one that replaced it.
        self._sack = bin_liner(state, self._prop("bin"))

    def _ashcan(self, state: HouseWorld) -> Entity:
        entity = state.entities.get(self._prop("bin"))
        if kind(entity) != ASSET:
            raise RuntimeError("take_out_trash required bin is missing")
        return entity

    def done(self, state: HouseWorld) -> bool:
        return (
            self.did(BINNING_ACTIVITY)
            and item_inside(state, self._sack, self._prop("kerb"))
            and bin_liner(state, self._prop("bin")) is not None
            and state.object(self._ashcan(state).id).closed
            and not state.agent(self._agent_id).held
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        bin_id, kerb_id = self._prop("bin"), self._prop("kerb")
        hands = state.agent(agent_id).held

        if not item_inside(state, self._sack, kerb_id):
            if self._sack not in hands:
                step = self._at_open_bin(state, agent_id)
                if step is not None:
                    return step
                return Intent("pickup", target=self._sack)
            if not state.agent(agent_id).faces(kerb_id):
                return Intent("go_to", target=kerb_id)
            return Action("place", target=self._sack, position=kerb_id)

        if not self.did(BINNING_ACTIVITY):
            if not state.agent(agent_id).faces(kerb_id):
                return Intent("go_to", target=kerb_id)
            return Intent("use", target=kerb_id)

        if bin_liner(state, bin_id) is None:
            fresh = self._clean_bag(state)
            if fresh is None:
                return None
            if fresh not in hands:
                step = open_step(state, state.parent(fresh))
                if step is not None:
                    return step
                return Intent("pickup", target=fresh)
            step = self._at_open_bin(state, agent_id)
            if step is not None:
                return step
            return Action("place", target=fresh, position=bin_id)

        if state.object(self._ashcan(state).id).is_open:
            if not state.agent(agent_id).faces(bin_id):
                return Intent("go_to", target=bin_id)
            return Intent("close", target=bin_id)
        return None

    def _at_open_bin(self, state: HouseWorld, agent_id: int) -> Intent | None:
        """Walk to the bin and open it; None once both are true."""
        bin_id = self._prop("bin")
        if not state.agent(agent_id).faces(bin_id):
            return Intent("go_to", target=bin_id)
        if state.object(self._ashcan(state).id).closed:
            return Intent("open", target=bin_id)
        return None


class TakeOutTrashScenario(Scenario):
    name = "take_out_trash"
    description = (
        "Somebody lifts the full bag out of the kitchen bin, carries it to the "
        "bin outside the house, drops it in and lines the empty bin with a "
        "clean bag."
    )
    scenes = ("home",)
    actors = (Actor(("adult", PRESENT)),)
    repeats = -1
    gaps = (0,)
    props = (
        Prop(
            key="bin",
            kind="asset",
            type="ashcan",
            rooms=KITCHEN_ROOMS,
            policy="require",
            part_item_type="trash-bag",
        ),
        # The kerbside bin belongs to no room, so no room is asked for: it
        # stands on the ground outside, where `place_outdoor_assets` put it.
        Prop(
            key="kerb",
            kind="asset",
            type="bin",
            policy="require",
            part_item_type="trash-bag",
        ),
        Prop(
            key="liner",
            type="trash-bag",
            rooms=KITCHEN_ROOMS,
            assets=("ashcan",),
            inside=True,
            policy="always_spawn",
        ),
        Prop(
            key="spares",
            type="trash-bag",
            count=SPARE_BAGS,
            rooms=KITCHEN_ROOMS,
            assets=("cabinet",),
            inside=None,
            policy="always_spawn",
        ),
    )
    episodes = (TakeOutTrashEpisode,)
