"""School day: the student packs a backpack, leaves, and comes back with it.

Two episodes bracket the hours the student is off stage. Leaving is deadline
bound — school does not wait — so it is the one routine that publishes a
``reservation_window``, which keeps a leisurely morning episode from overrunning
the departure.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ITEM, kind
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Episode, Priority, window_reservation
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import open_step

STUDY_ROOMS = ("child-bedroom", "kids_bedroom")
# Intents accept a concrete room id here. ``entrance_entryway`` is a room
# alias in the house declaration, while both home layouts instantiate it as
# the stable id ``entryway``.
ENTRY_ROOM = "entryway"
TEXTBOOK_COUNT = 2


class _SchoolEpisode(Episode):
    """Shared prop binding for the two ends of the school day."""

    timeout = 1_800

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._actor = None
        self._backpack = None
        self._textbooks: tuple[int, ...] = ()

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        self._actor = self.ctx.actors[0]
        self._backpack = self._prop("backpack")
        self._textbooks = tuple(self._props("textbooks"))

    def _props(self, key: str) -> list[int]:
        """Every id bound to a prop key declared with a `count` above one."""
        ids = self.ctx.props.get(key, ())
        if not ids:
            raise RuntimeError(f"{self.name} required prop {key!r} is not bound")
        return list(ids)

    def _inside_part(self, state: HouseWorld) -> int | None:
        """The backpack's own compartment."""
        return next(part.id for part in state.object(self._backpack).supports)

    def _holding(self, state: HouseWorld, item_id: int) -> bool:
        return item_id in state.agent(self._actor).held


class LeavingEpisode(_SchoolEpisode):
    """Pack the textbooks into the backpack, take it, and go."""

    name = "school_leaving"
    WINDOW: ClassVar[tuple[time, time]] = (time(7, 30), time(8, 30))
    priority = Priority.BODY

    def reservation_window(self, state: HouseWorld) -> tuple[int, int]:
        """Protect the departure window: school does not wait."""
        return window_reservation(state, self.WINDOW)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        if agent_id != self._actor:
            return None
        inside = self._inside_part(state)
        unpacked = [
            item_id
            for item_id in self._textbooks
            if item_id in state.entities and state.parent(item_id) != inside
        ]
        if unpacked:
            # Two hands cannot carry a backpack and two textbooks, so the books
            # go into the bag where they belong — which means opening it first.
            step = open_step(state, inside)
            if step is not None:
                return step
            for item_id in unpacked:
                if self._holding(state, item_id):
                    return Intent("place", target=self._backpack)
            return Intent("pickup", target=unpacked[0])

        backpack = state.entities.get(self._backpack)
        if kind(backpack) == ITEM and state.object(backpack.id).is_open:
            return Intent("close", target=self._backpack)
        if not self._holding(state, self._backpack):
            return Intent("pickup", target=self._backpack)
        return Intent("leave", room=ENTRY_ROOM)

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._actor]
        return agent is not None and not PRESENT.has(agent) and self._holding(state, self._backpack)


class ReturningEpisode(_SchoolEpisode):
    """Come home in the afternoon and put the backpack back where it lives."""

    name = "school_returning"
    WINDOW: ClassVar[tuple[time, time]] = (time(15), time(15, 45))
    priority = Priority.BODY

    def ready(self, state: HouseWorld) -> bool:
        # Deliberately not the default: the student is off stage until this
        # episode walks them back in.
        if self.WINDOW is not None and not state.outdoors.within(self.WINDOW):
            return False
        agent = state.entities[self.ctx.actors[0]]
        return agent is not None and not PRESENT.has(agent)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        if agent_id != self._actor:
            return None
        agent = state.entities[agent_id]
        if agent is None:
            return None
        if not PRESENT.has(agent):
            return Intent("arrive", room=ENTRY_ROOM)
        home = self._home_part("backpack")
        if home is not None and self._holding(state, self._backpack):
            return Intent("place", target=home)
        return None

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._actor]
        home = self._home_part("backpack")
        return (
            agent is not None
            and PRESENT.has(agent)
            and home is not None
            and state.parent(self._backpack) == home
        )


class SchoolDayScenario(Scenario):
    name = "school_day"
    description = (
        "The student packs their textbooks into a backpack and leaves for "
        "school in the morning, then comes back in the afternoon and puts the "
        "backpack away."
    )
    scenes = ("home",)
    actors = (Actor(("student",)),)
    repeats = -1
    gaps = (0, 3_600)
    props = (
        Prop(
            key="backpack",
            type="backpack",
            rooms=STUDY_ROOMS,
            assets=("wardrobe", "book_shelf"),
            owner_role=0,
        ),
        Prop(
            key="textbooks",
            type="textbook",
            count=TEXTBOOK_COUNT,
            rooms=STUDY_ROOMS,
            assets=("desk", "book_shelf"),
            owner_role=0,
        ),
    )
    episodes = (LeavingEpisode, ReturningEpisode)
