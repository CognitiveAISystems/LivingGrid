"""Office workday brackets: each worker arrives in the morning and leaves at night.

Only the two bounded events are episodes. The Director reserves an actor for a
whole active episode, so a workday held as one would block that worker's meetings,
tea breaks and printer runs; the hours between belong to the persona's ``work``
schedule block. Presence is owned here, read from each actor's own
persona presence windows, which is what staggers the arrivals.

One worker per run: a single episode over the whole office is only as good as its
narrowest persona window, and the two people whose window shut first were left
standing at their desks overnight while it ran the clock out on the others.
"""

from __future__ import annotations

from datetime import time
from random import Random

from livinggrid.household.catalog import Presence
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority, window_reservation
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario

# The owner's daily kit, and the gear bolted to the workstation. Both are staged
# on the desk: nothing here is carried, so loose kit would be dead world content.
WORK_ITEM_TYPES = ("laptop", "notebook", "pen", "phone")
WORKSTATION_ITEM_TYPES = ("monitor", "pc", "keyboard", "mouse")
# What a worker switches on when they sit down and off again when they go home.
POWERED_ITEM_TYPES = ("pc", "monitor", "laptop")


def _window(presence, key: str) -> tuple[time, time] | None:
    """This person's own presence window, or None when they declare none."""
    if presence is None:
        return None
    window = getattr(presence, key)
    return window.start, window.end


class _WorkdayEpisode(Episode):
    """Shared desk and prop binding for the two ends of one worker's day."""

    # Turning up and going home are not optional; the day is built around them.
    priority = Priority.BODY
    timeout = 2_400
    # Which persona window this end of the day runs on.
    PRESENCE_KEY = ""

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._desk = None
        self._powered: dict[str, int] = {}

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        self._desk = self._prop("desk")
        if kind(state.entities.get(self._desk)) != ASSET:
            raise RuntimeError("office_workday worker has no owned desk")
        self._powered = {
            item_type: self._prop(item_type) for item_type in POWERED_ITEM_TYPES
        }

    def _in_window(self, state: HouseWorld) -> bool:
        window = _window(self._presence(), self.PRESENCE_KEY)
        return window is not None and state.outdoors.within(window)

    def reservation_window(self, state: HouseWorld) -> tuple[int, int] | None:
        """This worker's own window, held against anything below it.

        A window this narrow is spent the moment a board game borrows the actor:
        priority alone does not protect it, because the scheduler only defends a
        window an episode declares.
        """
        window = _window(self._presence(), self.PRESENCE_KEY)
        return window_reservation(state, window) if window is not None else None

    def _presence(self) -> Presence | None:
        """The arrival and departure hours of this run's person, if they keep any."""
        persona = self.ctx.personas.get(self._agent_id)
        return persona.presence if persona is not None else None

    def _power_step(self, state: HouseWorld, on: bool) -> Intent | None:
        """The next gadget to switch, or None once they all match ``on``."""
        for item_id in self._powered.values():
            item = state.entities.get(item_id)
            if kind(item) == ITEM and bool(POWERED.has(item)) is not on:
                return Intent("turn_on" if on else "turn_off", target=item_id)
        return None


class ArrivalEpisode(_WorkdayEpisode):
    """The worker walks in on their own window and boots their workstation."""

    name = "office_arrival"
    PRESENCE_KEY = "arrive_window"

    def ready(self, state: HouseWorld) -> bool:
        # Deliberately not the default: this episode exists to bring an absent
        # actor on stage, so it arms precisely while they are still away.
        agent = state.entities[self._agent_id]
        return agent is not None and not PRESENT.has(agent) and self._in_window(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent is None:
            return None
        if not PRESENT.has(agent):
            return Intent("arrive", room=self._presence().entry_room)
        if not state.agent(agent_id).faces(self._desk):
            return Intent("go_to", target=self._desk)
        return self._power_step(state, True)

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._agent_id]
        return (
            agent is not None
            and PRESENT.has(agent)
            and state.agent(self._agent_id).faces(self._desk)
            and self._power_step(state, True) is None
        )


class DepartureEpisode(_WorkdayEpisode):
    """The worker shuts the workstation down and walks out on their own window."""

    name = "office_departure"
    PRESENCE_KEY = "leave_window"

    def ready(self, state: HouseWorld) -> bool:
        agent = state.entities[self._agent_id]
        return agent is not None and PRESENT.has(agent) and self._in_window(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent is None or not PRESENT.has(agent):
            return None
        step = self._power_step(state, False)
        if step is not None:
            # The switches are on the desk, and the day may have ended anywhere
            # else in the building.
            if not state.agent(agent_id).faces(self._desk):
                return Intent("go_to", target=self._desk)
            return step
        return Intent("leave", room=self._presence().entry_room)

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._agent_id]
        return agent is not None and not PRESENT.has(agent)


class OfficeWorkdayScenario(Scenario):
    """Every office worker owns a desk fitted with a real, powered workstation."""

    name = "office_workday"
    description = (
        "An office worker walks in through reception in the morning, powers up "
        "the workstation on their own desk, works the day on their schedule, "
        "then shuts it down and goes home in the evening."
    )
    scenes = ("office",)
    actors = (Actor(("worker",)),)
    repeats = -1
    # The personal presence windows do the gating; the trailing gap keeps a
    # finished evening from re-arming the next morning's episode on the spot.
    gaps = (0, 3_600)
    props = (
        Prop(
            key="desk",
            kind="asset",
            type="desk",
            owner_role=0,
            policy="require",
            part_item_type="laptop",
        ),
        *tuple(
            Prop(
                key=item_type,
                type=item_type,
                owner_role=0,
                policy="always_spawn",
                assets=("desk",),
                lacks=(POWERED,) if item_type in POWERED_ITEM_TYPES else (),
            )
            for item_type in WORK_ITEM_TYPES + WORKSTATION_ITEM_TYPES
        ),
    )
    episodes = (ArrivalEpisode, DepartureEpisode)
