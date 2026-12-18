"""Board game: the box comes off the shelf onto the table, and goes back.

Two people play. The one who owns the game fetches the box and returns it
afterwards; the other only joins once the box is on the table. Play is an
occupation of the box, so both players run it against the same item and each
finishes their own run of it.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .gathering import GatheringEpisode
from livinggrid.living.queries import item_at_asset

# Room types are matched verbatim against what the house configs declare. The
# office plays in the lounge, where the sofas stand round a coffee table.
GAME_ROOMS = ("living-room", "main_living-room", "lounge")


class BoardGameEpisode(GatheringEpisode):
    name = "board_game"
    WINDOW: ClassVar[tuple[time, time]] = (time(15), time(21))
    ACTIVITY = "playing"
    ANCHOR_KEY = "table"
    # Half an hour of play, plus fetching the box and returning it to the shelf.
    timeout = 3_000

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._box = None
        self._home = None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        super().on_start(state, rng)
        self._box = self._prop("board-game")
        self._home = self._home_part("board-game")

    @property
    def _owner_id(self) -> int:
        return self.ctx.actors[0]

    def _use_target(self, state: HouseWorld) -> int:
        del state
        return self._box

    def _stowed(self, state: HouseWorld) -> bool:
        return state.parent(self._box) == self._home

    def done(self, state: HouseWorld) -> bool:
        return super().done(state) and self._stowed(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id not in self._seats or agent is None or not PRESENT.has(agent):
            return None

        on_table = item_at_asset(state, self._box, self._anchor)
        if agent_id != self._owner_id:
            # A guest has nothing to carry: wait for the game to be laid out.
            return self._gather_step(state, agent_id) if on_table else Action("wait")

        finished = agent_id in self._finished
        if self._box in state.agent(agent_id).held:
            return Intent("place", target=self._home if finished else self._anchor)
        if not finished and not on_table:
            return Intent("pickup", target=self._box)
        if finished and not self._stowed(state):
            if self._finished != set(self._seats):
                # The owner finishing first does not end a shared game. Keep
                # the exact box on the table until every participant's own
                # activity has completed, or moving it interrupts their work.
                step = self._gather_step(state, agent_id)
                return step if step is not None else Action("wait")
            # The box only goes back once the body is off the seat.
            step = self._gather_step(state, agent_id)
            return step if step is not None else Intent("pickup", target=self._box)
        return self._gather_step(state, agent_id)


class BoardGameScenario(Scenario):
    """Two players set a board game up on a table, play, and put it away."""

    name = "board_game"
    description = (
        "Two players take a board game off the shelf, play it at the table, and put the box back."
    )
    scenes = ("home", "office")
    actors = (Actor(("board-gamer",)), Actor((PRESENT,)))
    repeats = -1
    gaps = (7_200,)
    props = (
        Prop(
            key="table",
            kind="asset",
            types=("coffee_table", "table"),
            rooms=GAME_ROOMS,
            policy="require",
            part_item_type="board-game",
        ),
        Prop(
            key="board-game",
            type="board-game",
            rooms=GAME_ROOMS,
            assets=("shelf", "book_shelf", "tv-stand"),
            owner_role=0,
        ),
    )
    episodes = (BoardGameEpisode,)
