"""The places of the world as the state shows them: the outdoors with its clock, the house, and its rooms."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from livinggrid.core.space import Location, Pose
from livinggrid.core.world import Entity
from .agents import NEXT_ROOMS, WHOLE_HOUSE
from .keys import State, Property
from .graph import AGENT, ASSET, HOUSE, ITEM, kind
from .objects import PASSAGE, PRESENT
from .space import Doorway


if TYPE_CHECKING:
    from .house import HouseWorld

# The house's time, in seconds from the epoch; the clock transition moves it.
TIME = State("time")
EPOCH = datetime(1970, 1, 1)
# The house's time when a run starts, unless it is given another: a Monday morning.
START = datetime(2026, 3, 2, 6, 55)

# The name the house plan gives a room; the room's `name` is the room's type.
TITLE = Property("title")


class Place:
    """A place in the world — the outdoors, the house, a room — read through the state; it has no mass and keeps nothing of its own."""

    def __init__(self, state: HouseWorld, entity_id: int) -> None:
        self.state = state
        self.id = entity_id

    @property
    def entity(self) -> Entity:
        return self.state.entities[self.id]

    @property
    def cells(self) -> frozenset[Location]:
        """The cells the place spans."""
        return self.state.space.locations(self.id)


class Outdoors(Place):
    """The outdoors round the house: its clock, the agents in it, and how far what they do carries."""

    @property
    def cells(self) -> frozenset[Location]:
        space = self.state.space
        return frozenset((x, y) for x in range(space.width) for y in range(space.height))

    @property
    def time(self) -> datetime:
        """The time of day and the date: the outdoors' `time`."""
        return EPOCH + timedelta(seconds=TIME.of(self.entity))

    def within(self, window: tuple[time, time]) -> bool:
        """Whether the time of day is inside a half-open window; a window may cross midnight."""
        start, end = window
        now = self.time.time()
        return start <= now < end if start <= end else now >= start or now < end

    @property
    def house(self) -> House:
        return House(self.state, self.state.of(HOUSE)[0].id)

    def standing(self, but: int | None = None) -> set[Location]:
        """Locations present agents stand on, leaving one agent out."""
        state = self.state
        return {state.space.pose(agent.id).location for agent in state.of(AGENT) if PRESENT.has(agent) and agent.id != but}

    def zone(self, pose: Pose, shape: tuple) -> list[Location]:
        """The locations an agent's shape covers from a pose, less far ones in a room it is not in and no open span joins to its own;
        touching ones always stay."""
        space = self.state.space
        here = space.rooms_at(pose.location)
        covered = space.zone(pose, shape)
        if not here:
            return covered
        here = here.union(*(doorway.rooms for doorway in space.doorways() if not doorway.door and not here.isdisjoint(doorway.rooms)))
        touching = space.around(pose.location)
        return [location for location in covered if location in touching or not here.isdisjoint(space.rooms_at(location))]

    def hearers(self, origin: Location, loudness: str, source_id: int | None = None) -> list[int]:
        """Present agents other than the source who hear a sound of this loudness made at a location.

        Speech carries through its room, a loud sound also through the doorways around it, an alarm through the whole house.
        """
        state = self.state
        listeners = [agent for agent in state.of(AGENT) if PRESENT.has(agent) and agent.id != source_id]
        rooms = self.rooms_within(origin, loudness)
        return sorted(agent.id for agent in listeners if rooms is None or rooms & state.space.rooms_at(state.space.pose(agent.id).location))

    def rooms_within(self, location: Location, extent: str) -> set[int] | None:
        """The rooms a sense of this extent covers from a location: its own, also those a doorway joins to it, or the whole house as None."""
        if extent == WHOLE_HOUSE:
            return None
        rooms = self.state.space.rooms_at(location)
        return self.house.joined(rooms) if extent == NEXT_ROOMS else rooms


class House(Place):
    """The house: its rooms, the doorways between them, the walls round them, and where an agent may walk."""

    @property
    def cells(self) -> frozenset[Location]:
        """The floor of every room and every doorway."""
        return frozenset().union(*(room.cells for room in self.rooms), *(doorway.cells for doorway in self.doorways))

    @property
    def rooms(self) -> list[Room]:
        """The rooms, as the grid lays them out."""
        return [Room(self.state, room_id) for room_id in self.state.space.rooms()]

    @property
    def doorways(self) -> list[Doorway]:
        return self.state.space.doorways()

    @property
    def entrance(self) -> Doorway:
        """The doorway out of the house: the one that borders a single room."""
        return next(doorway for doorway in self.doorways if len(doorway.rooms) == 1)

    @property
    def walls(self) -> frozenset[Location]:
        return self.state.space.walls()

    def joined(self, rooms: set[int]) -> set[int]:
        """The rooms a doorway joins to these, these included."""
        return set(rooms).union(*(Room(self.state, room_id).neighbours for room_id in rooms))

    def assets_at(self, location: Location) -> list[int]:
        """Assets standing on a location, by id."""
        state = self.state
        return [entity_id for entity_id in state.space.entities_at(location) if kind(state.entities[entity_id]) == ASSET]

    def walkable(self, location: Location) -> bool:
        """Whether a route may cross a location; a shut door counts, since it is opened on the way."""
        space = self.state.space
        solid = space.blocker(location)
        return space.is_free(location) or (solid is not None and PASSAGE.has(self.state.entities[solid]))


class Room(Place):
    """A room: what the plan calls it, its floor, the doorways out of it, and the assets in it."""

    @property
    def title(self) -> str:
        return TITLE.of(self.entity)

    @property
    def names(self) -> set[str]:
        """Every name a declaration may use for the room: its title, its type, and `<variant>_<type>`."""
        room = self.entity
        return {TITLE.of(room), room.name} | {f"{prop}_{room.name}" for prop in room.predicates if prop != TITLE}

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """The floor's extent: x_min, y_min, x_max, y_max."""
        return self.state.space.bounds(self.cells)

    @property
    def interior(self) -> set[Location]:
        """The floor locations whose every neighbour, diagonals included, is floor too."""
        return self.state.space.interior(self.cells)

    def inside(self, passage: Location, depth: int) -> list[Location]:
        """The first `depth` floor locations straight in from a passage in the room's wall."""
        return self.state.space.inside(self.cells, passage, depth)

    @property
    def doorways(self) -> list[Doorway]:
        return [doorway for doorway in self.state.space.doorways() if self.id in doorway.rooms]

    @property
    def neighbours(self) -> set[int]:
        """The rooms its doorways lead into, itself among them."""
        return set().union(*(doorway.rooms for doorway in self.doorways))

    @property
    def assets(self) -> list[Entity]:
        """The assets standing in the room."""
        return self.state.kids(self.id, ASSET)

    def entry(self, but: int | None = None) -> Location | None:
        """The first bare interior cell an agent may step onto, leaving one agent out of the way."""
        state = self.state
        others = state.outdoors.standing(but=but)
        for cell in sorted(self.interior, key=lambda cell: (cell[1], cell[0])):
            bare = not any(kind(state.entities[placed]) in (ASSET, ITEM) for placed in state.space.entities_at(cell))
            if bare and cell not in others and state.space.standable(cell):
                return cell
        return None
