"""Shared finite-state workflow for gatherings: several people, one occupation.

The multi-actor counterpart of `staged_activity`: everyone seats around one anchor
and runs the same `activity:<name>` against a shared target, each finishing their own
run of it. The episode ends only once all have finished *and* stepped off
their seats — dispersing is the observable half of the outcome, not a flag.
"""

from __future__ import annotations

from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.queries import nearest_reaching_stations


class GatheringEpisode(Episode):
    """Seat every actor around one anchor and share an occupation of it."""

    # Sitting down together for its own sake; a meeting raises this.
    priority = Priority.IDLE
    ACTIVITY: ClassVar[str] = ""
    ANCHOR_KEY: ClassVar[str] = ""

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._anchor = None
        self._seats: dict[int, int | None] = {}

    @property
    def required_stations(self) -> set[int]:
        """The table this gathering forms around."""
        bound = self.ctx.props.get(self.ANCHOR_KEY) or ()
        return {bound[0]} if bound else set()

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        if not self.ACTIVITY or not self.ANCHOR_KEY:
            raise RuntimeError(f"{self.name} has an invalid gathering definition")
        self._anchor = self._prop(self.ANCHOR_KEY)
        # Fewer stations than actors is normal — one sofa seats a family — so
        # roles wrap round the list and Occupy picks a free cell of its own.
        stations = nearest_reaching_stations(
            state,
            self._anchor,
            count=len(self.ctx.actors),
        )
        self._seats = {
            actor_id: (stations[role % len(stations)] if stations else None)
            for role, actor_id in enumerate(self.ctx.actors)
        }

    def _use_target(self, state: HouseWorld) -> int:
        """What the occupation runs against; the anchor unless overridden."""
        del state
        return self._anchor

    @property
    def _finished(self) -> set[int]:
        """The participants that have completed the occupation."""
        return {event.args[0] for event in self.trace if event.name == self.ACTIVITY and event.args[0] in self._seats}

    def _station_owner(self, state: HouseWorld, part_id: int) -> int | None:
        part = state.entities.get(part_id)
        return None if part is None else state.parent(part.id)

    def _dispersed(self, state: HouseWorld) -> bool:
        return all(
            not OCCUPIES.has(state.entities[actor_id])
            for actor_id in self._seats
            if actor_id in state.entities
        )

    def done(self, state: HouseWorld) -> bool:
        return self._finished == set(self._seats) and self._dispersed(state)

    def _gather_step(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        """Sit, occupy, wait out the activity, then step off the seat."""
        agent = state.entities[agent_id]
        seat = self._seats[agent_id]
        occupied = OCCUPIES.of(agent)

        if agent_id in self._finished:
            return Intent("vacate") if occupied is not None else None
        running = state.agent(agent_id).progress
        if running is not None and running.name == self.ACTIVITY:
            return Action("wait")
        if seat is None:
            # Some generated layouts contain seating in the same room but not
            # within interaction range of the anchor. Standing at the anchor
            # is a truthful fallback; repeatedly sitting remotely is not.
            return (
                Intent("vacate")
                if occupied is not None
                else Intent("use", target=self._use_target(state))
            )
        if occupied is not None and self._station_owner(state, occupied) != seat:
            # Sat down elsewhere earlier: the anchor is out of reach from there.
            return Intent("vacate")
        if occupied is None:
            return Intent("occupy", target=seat)
        return Intent("use", target=self._use_target(state))

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id not in self._seats or agent is None or not PRESENT.has(agent):
            return None
        return self._gather_step(state, agent_id)

