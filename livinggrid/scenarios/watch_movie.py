"""Evening film: switch the television on, watch it, switch it off.

Reach is the cells in front of the body, so the occupation runs where the
screen is: the viewer walks up to the television and stays with it for the
film. Sitting down across the room would put the set out of reach and the
`use` intent would only walk the body back to it.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario

WATCH_ACTIVITY = "watching"
WATCH_ROOMS = ("living-room", "main_living-room")


class WatchMovieEpisode(Episode):
    name = "watch_movie"
    WINDOW: ClassVar[tuple[time, time]] = (time(19), time(22, 30))
    # The film itself runs 45 minutes; the budget covers the walk either side.
    timeout = 3_600
    priority = Priority.IDLE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._tv = None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        ids = self.ctx.props.get("tv", ())
        if not ids:
            raise RuntimeError(f"{self.name} required prop 'tv' is not bound")
        self._tv = ids[0]

    def _powered(self, state: HouseWorld) -> bool:
        asset = state.entities.get(self._tv)
        if asset is None:
            raise RuntimeError(f"{self.name} television {self._tv!r} disappeared")
        return POWERED.has(asset)

    def done(self, state: HouseWorld) -> bool:
        return self.did(WATCH_ACTIVITY) and not self._powered(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        if self.did(WATCH_ACTIVITY):
            return Intent("turn_off", target=self._tv) if self._powered(state) else None
        running = state.agent(agent_id).progress
        if running is not None and running.name == WATCH_ACTIVITY:
            return Action("wait")
        if not self._powered(state):
            return Intent("turn_on", target=self._tv)
        return Intent("use", target=self._tv)


class WatchMovieScenario(Scenario):
    name = "watch_movie"
    description = "Someone turns the television on, watches a film, and turns it off."
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (12 * 3_600,)
    props = (
        Prop(
            key="tv",
            kind="asset",
            type="tv",
            rooms=WATCH_ROOMS,
            policy="require",
        ),
    )
    episodes = (WatchMovieEpisode,)
