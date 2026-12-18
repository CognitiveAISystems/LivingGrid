"""Episodes: one phase of a scenario, who it outranks and when it may run, and the events it remembers."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from enum import Enum, IntEnum, auto
from random import Random
from typing import ClassVar

from livinggrid.core.world import Applied
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.clock import SECONDS_PER_TICK

from .intents import Intent
from .scenario import ScenarioContext, assets_of_type, items_of_type

# Default episode timeout in ticks.
DEFAULT_EPISODE_TIMEOUT = 900
# Waking hours for a routine that names no window of its own. An episode
# outranks the persona's `sleep` block, so these bounds are what keeps a
# windowless routine from getting somebody out of bed: the earliest riser wakes
# at 07:00 and the latest sleeper turns in at 23:00.
DEFAULT_EPISODE_WINDOW = (time(7), time(22, 30))


class EpisodeAction(Enum):
    BACKGROUND = auto()


BACKGROUND = EpisodeAction.BACKGROUND


class Priority(IntEnum):
    """Who gets the actor when two episodes want them at once.

    The scheduler admits the highest first, and an episode may not start a span
    that runs into a window reserved by something above it. Ranked by what the
    world does to somebody who misses it: an appliance asked for at four o'clock
    is wrong at five, a meal not eaten is a day gone hungry, a task the robot was
    set waits, and the washing up waits longer.
    """

    IDLE = 0
    CHORE = 1
    NORMAL = 2
    BODY = 3
    CRITICAL = 4


def window_reservation(state: HouseWorld, window: tuple[time, time]) -> tuple[int, int]:
    """Today's occurrence of this window in ticks, or tomorrow's once it shut."""
    now = state.outdoors.time
    day = now.date() + timedelta(days=now.time() >= window[1])
    start, end = (state.tick + int((datetime.combine(day, edge) - now).total_seconds()) // SECONDS_PER_TICK for edge in window)
    return start, end


def _room_names(state: HouseWorld, entity_id: int) -> set[str]:
    """Every name a declaration could use for the room this entity stands in."""
    entity = state.entities[entity_id]
    cell = state.object(entity_id).cell
    rooms = {state.object(entity_id).room} if kind(entity) == ASSET else state.space.rooms_at(cell) if cell else set()
    return {name for room_id in rooms if room_id for name in state.room(room_id).names}


class Episode:
    """A single phase of a scenario."""

    name: ClassVar[str] = "episode"
    timeout: ClassVar[int] = DEFAULT_EPISODE_TIMEOUT
    WINDOW: ClassVar[tuple[time, time] | None] = None
    # What this episode outranks when both want the same actor.
    priority: ClassVar[Priority] = Priority.NORMAL

    def __init__(self, ctx: ScenarioContext) -> None:
        self.ctx = ctx
        # The tick this activation began; the Director sets it before on_start.
        self.started_at = 0
        # The tick this activation first met its goal. A slot held past it does
        # not un-succeed, and `done` stays a pure query of the world.
        self.done_tick: int | None = None
        # What happened since this activation began, until the next phase of the pass starts; the Director adds each tick's events.
        self.trace: list[Applied] = []
        # The phase of the pass before this one; None for the first.
        self.previous: Episode | None = None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        """Initialize episode state."""

    def last_tick_events(self, state: HouseWorld) -> list[Applied]:
        """The transitions applied on the tick just run; what they changed is still where they left it."""
        return [event for event in self.trace if event.tick == state.tick - 1]

    def did(self, name: str, target: int | None = None) -> bool:
        """Whether this episode's actor finished an action of this transition, on this target if one is named, since the activation began."""
        return self.first(name, target) is not None

    def first(self, name: str, target: int | None = None) -> int | None:
        """The tick this episode's actor first finished an action of this transition, on this target if one is named."""
        return next(
            (event.tick for event in self.trace
             if event.name == name and event.args[0] == self._agent_id and (target is None or event.args[1].target == target)),
            None,
        )

    @property
    def _agent_id(self) -> int:
        """The actor this episode drives. Single-actor episodes take the first."""
        return self.ctx.actors[0]

    def _prop(self, key: str) -> int:
        """The single id bound to a declared prop key."""
        ids = self.ctx.props.get(key, ())
        if not ids:
            raise RuntimeError(f"{self.name} required prop {key!r} is not bound")
        return ids[0]

    def prop_candidates(self, state: HouseWorld, key: str) -> list[int]:
        """Entities alive right now that answer this prop's declaration.

        Staging guarantees such an entity exists where the scenario wants it, but
        *which* one an episode works with is chosen when it starts, not hours earlier
        at scene build: the staged instance may have been eaten, cut, carried off or
        switched by then, and nothing owns it. So a key means the declaration, not
        the bound id. Declared `states` and `lacks` are re-checked here for the same reason.
        """
        declaration = self.ctx.declaration(key)
        required, states, lacks = declaration.properties, declaration.states, declaration.lacks
        found: list[int] = []
        for entity_type in declaration.types or (declaration.type,):
            if declaration.kind == "asset":
                found += assets_of_type(state, entity_type, has=required, lacks=lacks, states=states)
                continue
            # An item keeps only its base type and wears a compound name's
            # modifiers as properties, so `pork_pack` is a `pack` that is
            # `pork`. Asking for the compound type itself would match nothing.
            base, modifiers = self.ctx.catalog.split_item(entity_type)
            found += items_of_type(state, base, has=(*required, *modifiers), lacks=lacks, states=states)
        candidates = sorted(found)
        rooms = set(declaration.rooms)
        if not rooms:
            return candidates
        return [entity_id for entity_id in candidates if _room_names(state, entity_id) & rooms]

    def _home_part(self, key: str) -> int:
        """The part staging put this item prop on, for every pass alike."""
        return self.ctx.homes[key][0]

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | EpisodeAction | None:
        """Return the actor action or intent for the current tick."""
        return None

    def update(self, state: HouseWorld) -> None:
        """Latch success before this activation is judged.

        `done` is asked every tick until it holds, so an episode latching its
        progress from its trace while answering it keeps up.
        """
        if self.done_tick is None and self.done(state):
            self.done_tick = state.tick

    def finished(self, elapsed: int) -> bool:
        return elapsed >= self.timeout or self.done_tick is not None

    @property
    def required_agents(self) -> set[int]:
        """Agents this episode occupies (its cast actors; empty before casting)."""
        return set(self.ctx.actors)

    @property
    def required_stations(self) -> set[int]:
        """Asset this episode settles a body at, and nobody else may.

        Two people sent to the same sofa stand on the cells each other needs to
        approach it from and neither ever reaches it, so a shared anchor is a
        deadlock rather than a queue. Episodes that put a body at a named piece
        of assets declare it; the rest need nothing.
        """
        return set()

    def ready(self, state: HouseWorld) -> bool:
        # A reserved actor must be physically present before an episode can arm.
        # Otherwise an off-stage persona can speak or be moved from its retained
        # internal position. Arrival/leave routines that intentionally control
        # presence override ready() and do not call this default.
        if not all(PRESENT.has(state.entities[agent_id]) for agent_id in self.required_agents):
            return False
        return state.outdoors.within(self.WINDOW or DEFAULT_EPISODE_WINDOW)

    def reservation_window(self, state: HouseWorld) -> tuple[int, int] | None:
        """Half-open activation window protected from lower-priority work.

        Declared, never inferred from `WINDOW`: a routine with a window hours
        wide would reserve the day rather than the hour it needs.
        """
        return None

    def done(self, state: HouseWorld) -> bool:
        """Return whether the episode has completed."""
        return False
