"""Evening hobby routine: the soldering kit comes out, and goes back.

The kit lives in a wardrobe drawer. The hobbyist lays it out on their own desk,
sits down on the chair beside it, solders, and then returns every piece to the
part it came from — the one staging laid the kit out on, which is the same
drawer on every pass no matter where the previous one left off.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import item_at_asset, nearest_reaching_stations

SOLDERING_ACTIVITY = "soldering"
HOBBY_ITEMS = (
    "soldering-iron",
    "solder",
    "multimeter",
    "microchip",
    "power-supply",
)
# Room types are matched verbatim against what the house configs declare, and
# only a bedroom holds both a desk and the wardrobe the kit is stored in.
HOBBY_ROOMS = ("bedroom", "master_bedroom", "kids_bedroom", "guest_bedroom")


class SolderingEpisode(Episode):
    name = "soldering"
    WINDOW: ClassVar[tuple[time, time]] = (time(20), time(22))
    # Ten minutes of soldering plus ten trips between the wardrobe and the
    # desk. The trips set the budget, not the work: a bedroom in the big house
    # is wide enough that half the passes finished with the last piece still in
    # hand when the clock was 1800.
    timeout = 2_400
    priority = Priority.IDLE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._desk = None
        self._items: dict[str, int] = {}
        self._home: dict[str, int] = {}

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        self._desk = self._prop("work-part")
        self._items = {key: self._prop(key) for key in HOBBY_ITEMS}
        self._home = {key: self._home_part(key) for key in HOBBY_ITEMS}

    def _packed_up(self, state: HouseWorld) -> bool:
        return all(
            state.parent(item_id) == self._home[key]
            for key, item_id in self._items.items()
        )

    def _soldering(self, state: HouseWorld) -> bool:
        """Whether the activity process is still counting down on this agent."""
        running = state.agent(self._agent_id).progress
        return running is not None and running.name == SOLDERING_ACTIVITY

    @property
    def required_stations(self) -> set[int]:
        """The desk this kit is laid out on; its chair is chosen at that desk."""
        bound = self.ctx.props.get("work-part") or ()
        return {bound[0]} if bound else set()

    def done(self, state: HouseWorld) -> bool:
        return self.did(SOLDERING_ACTIVITY) and self._packed_up(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or not PRESENT.has(agent):
            return None
        soldered = self.did(SOLDERING_ACTIVITY)
        if soldered and self._packed_up(state):
            return None

        hands = state.agent(agent_id).held
        for key, item_id in self._items.items():
            if item_id in hands:
                return Intent("place", target=self._home[key] if soldered else self._desk)

        if not soldered:
            for item_id in self._items.values():
                if not item_at_asset(state, item_id, self._desk):
                    return Intent("pickup", target=item_id)
            if self._soldering(state):
                return Action("wait")
            # The seat has to reach the desk, not merely share the room with
            # it: a chair by the far wall sends the body walking back to the
            # work part, walking clears the occupation, and the two intents
            # trade places until the episode times out. No such chair means
            # soldering on your feet.
            seats = nearest_reaching_stations(state, self._desk, asset_type="chair")
            if seats and not OCCUPIES.has(agent):
                return Intent("occupy", target=seats[0])
            return Intent("use", target=self._items["soldering-iron"])

        if OCCUPIES.has(agent):
            return Intent("vacate")
        for key, item_id in self._items.items():
            if state.parent(item_id) != self._home[key]:
                return Intent("pickup", target=item_id)
        return None


class SolderingScenario(Scenario):
    """A hobbyist lays a soldering kit out on their desk, works, and packs up."""

    name = "soldering"
    description = (
        "A hobbyist takes the soldering kit out of the wardrobe, lays it out "
        "on their desk, sits and solders, then puts every piece back."
    )
    actors = (Actor(("solderer",)),)
    repeats = -1
    gaps = (3_600,)
    props = (
        Prop(
            key="work-part",
            kind="asset",
            type="desk",
            rooms=HOBBY_ROOMS,
            owner_role=0,
            policy="require",
            part_item_type="soldering-iron",
        ),
    ) + tuple(
        Prop(
            key=item_type,
            type=item_type,
            rooms=HOBBY_ROOMS,
            assets=("wardrobe",),
            inside=True,
            owner_role=0,
        )
        for item_type in HOBBY_ITEMS
    )
    episodes = (SolderingEpisode,)
