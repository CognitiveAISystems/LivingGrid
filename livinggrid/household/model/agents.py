"""The agents of the house: the action each takes, what it comes to, and what an agent holds, reaches, sees and hears."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Literal

from livinggrid.core.space import Location, Pose
from livinggrid.core.world import Entity
from .graph import AGENT, ASSET, PART, ROOM, kind
from .keys import State, Property
from .objects import PRESENT, Object


# The part an agent holds objects with.
HANDS = "hands"
# What an agent reaches: a shape. What it sees: a shape, or an extent.
REACH = Property("reach")
SIGHT = Property("sight")
# How far a sense carries without a shape: the agent's room, the rooms next door, the whole house.
IN_ROOM, NEXT_ROOMS, WHOLE_HOUSE = "room", "next_room", "house"
EXTENTS = (IN_ROOM, NEXT_ROOMS, WHOLE_HOUSE)
# The station part an agent is on.
OCCUPIES = State("occupies")
# An agent lying on the floor after a fall.
POSTURE = State("posture")
FALLEN = "fallen"
# A part an agent takes up, in the posture its value names: `station: seated`.
STATION = Property("station")

# The shapes an agent reaches and sees with by default: the three cells before it and the three beyond them,
# and a triangle of eight rows opening ahead, its own cell at the tip.
ARM, EYES = "rect 3x2", "cone 8"


@cache
def offsets(shape: str) -> tuple[tuple[int, int], ...]:
    """The (ahead, aside) offsets a shape covers.

    `rect WxD` is W cells wide and D deep before the agent; `cone N` a triangle of N rows from its own cell;
    `disc R` the cells within R of it; `cells a,s a,s …` the offsets listed.
    """
    form, _, size = shape.partition(" ")
    if form == "rect":
        wide, deep = map(int, size.split("x"))
        return tuple((ahead, aside) for ahead in range(1, deep + 1) for aside in range(-(wide // 2), wide - wide // 2))
    if form == "cone":
        return tuple((ahead, aside) for ahead in range(int(size)) for aside in range(-ahead, ahead + 1))
    if form == "disc":
        radius = int(size)
        return tuple((ahead, aside) for ahead in range(-radius, radius + 1) for aside in range(-radius, radius + 1) if ahead * ahead + aside * aside <= radius * radius)
    if form == "cells":
        return tuple((int(ahead), int(aside)) for ahead, aside in (cell.split(",") for cell in size.split()))
    raise ValueError(f"unknown shape {shape!r}; expected rect WxD, cone N, disc R or cells a,s …")


# An agent's action: its verb, and a predicate for each field it sets.
ACTION = "action"
FIELDS = {field: f"{ACTION}-{field.replace('_', '-')}" for field in ("target", "position", "text", "share", "item_type")}


@dataclass(frozen=True)
class Action:
    """One primitive action of an agent: what to do, what to do it to, and what else it names.

    An agent's action is its `action` predicate and the `action-<field>` ones beside it; a location takes two, `-x` and `-y`.
    """

    verb: str
    target: int | Location | None = None
    # Where the target goes: a part, a holder of parts, an agent's hands, or a floor cell.
    position: int | Location | None = None
    text: str | None = None
    # The share of what is there the gesture takes: "all", "half", "third", "quarter".
    share: str | None = None
    # The one type of object the gesture takes; unset means everything the destination accepts.
    item_type: str | None = None

    def entities(self) -> tuple[int, ...]:
        """The entities the action names, which the agent must be able to touch."""
        return tuple(named for named in (self.target, self.position) if isinstance(named, int))

    @property
    def predicates(self) -> dict[str, bool | int | str]:
        """The predicates that carry the action on its agent; unset fields are left out."""
        facts: dict[str, bool | int | str] = {ACTION: self.verb}
        for field, key in FIELDS.items():
            value = getattr(self, field)
            if isinstance(value, tuple):
                facts[f"{key}-x"], facts[f"{key}-y"] = value
            elif value is not None:
                facts[key] = value
        return facts

    @classmethod
    def read(cls, predicates: dict) -> Action | None:
        """The action an agent's predicates carry, if any."""
        if ACTION not in predicates:
            return None
        fields = {}
        for field, key in FIELDS.items():
            if key in predicates:
                fields[field] = predicates[key]
            elif f"{key}-x" in predicates:
                fields[field] = (predicates[f"{key}-x"], predicates[f"{key}-y"])
        return cls(predicates[ACTION], **fields)


@dataclass(frozen=True)
class ActionResult:
    """What came of an action."""

    status: Literal["running", "succeeded", "failed"]
    reason: str | None = None  # Only a failure carries one.


RUNNING = ActionResult("running")
SUCCEEDED = ActionResult("succeeded")
PRECONDITION_FAILED = ActionResult("failed", "precondition_failed")
NOT_REACHABLE = ActionResult("failed", "not_reachable")
UNSUPPORTED_ACTION = ActionResult("failed", "unsupported_action")
BLOCKED = ActionResult("failed", "blocked")  # An agent stands in the way.
HANDS_FULL = ActionResult("failed", "hands_full")  # The work needs a free hand.


@dataclass(frozen=True)
class Progress:
    """A durative action under way: which transition runs it, and the request."""

    name: str
    action: Action


class Agent(Object):
    """An agent in the house, read through its predicates, its hands part and its place in space; it keeps nothing of its own."""

    @property
    def present(self) -> bool:
        return PRESENT.has(self.entity)

    @property
    def action(self) -> Action | None:
        """The action the agent has taken and not yet finished."""
        return Action.read(self.entity.predicates)

    def act(self, action: Action | None) -> None:
        """Take an action in place of the one the agent has; None drops it."""
        predicates = self.entity.predicates
        for key in [key for key in predicates if key == ACTION or key.startswith(f"{ACTION}-")]:
            del predicates[key]
        if action is not None:
            predicates.update(action.predicates)

    # --- what an agent holds and does

    @property
    def progress(self) -> Progress | None:
        """The durative action the agent has under way, if any."""
        key = (self.id, self.action)
        return next((Progress(name, key[1]) for name, running in self.state.transitions.items() if key in running), None)

    @property
    def hands(self) -> int:
        """The id of the part the agent holds objects with."""
        return next(part.id for part in self.state.kids(self.id, PART) if part.name == HANDS)

    @property
    def held(self) -> list[int]:
        """Ids of the items in the agent's hands."""
        return list(self.state.children[self.hands])

    @property
    def hands_full(self) -> bool:
        return not self.state.part(self.hands).can_take

    @property
    def hand_item(self) -> Entity | None:
        """The first item the agent holds."""
        held = self.state.kids(self.hands)
        return held[0] if held else None

    def held_with(self, predicate: str) -> Entity | None:
        """The first held item carrying a predicate: the knife, whichever hand it is in."""
        return next((item for item in self.state.kids(self.hands) if predicate in item.predicates), None)

    def shape(self, sense: str) -> tuple:
        """The offsets the agent reaches or sees with: `sense` is REACH or SIGHT."""
        return offsets(self.entity.predicates[sense])

    @property
    def station(self) -> int | None:
        """The station part the agent occupies, if any."""
        return OCCUPIES.of(self.entity)

    @property
    def posture(self) -> str | None:
        """How the agent rests: the posture of its station, `fallen` on the floor, None on its feet."""
        station = self.station
        if station is not None:
            return STATION.of(self.state.entities[station])
        return POSTURE.of(self.entity)

    # --- what an agent reaches, sees and hears

    @property
    def front_cells(self) -> list[Location]:
        """The locations the agent reaches from where it stands; none while it is off stage."""
        if not self.present:
            return []
        return self.state.outdoors.zone(self.pose, self.shape(REACH))

    @property
    def at_hand(self) -> list[int]:
        """Assets in the agent's front zone or under its feet, by id."""
        locations = [*self.front_cells, self.pose.location]
        return sorted({asset_id for location in locations for asset_id in self.state.house.assets_at(location)})

    def faces(self, entity_id: int) -> bool:
        """Whether an entity stands in the agent's front zone."""
        return not self.state.space.locations(entity_id).isdisjoint(self.front_cells)

    def sight(self, extent: str | None = None) -> set[Location] | None:
        """The locations the agent sees, None for the whole house; none while it is off stage.

        Sight is a shape, seen along straight lines nothing opaque breaks, or an extent: its room, the rooms next door, the house.
        `extent` stands in for the agent's own sight.
        """
        if not self.present:
            return set()
        state, pose = self.state, self.pose
        seen = extent or self.entity.predicates[SIGHT]
        if seen not in EXTENTS:
            return set(state.space.sight(pose, offsets(seen)))
        rooms = state.outdoors.rooms_within(pose.location, seen)
        return None if rooms is None else {pose.location}.union(*(state.space.locations(room_id) for room_id in rooms))

    def perceived(self, extent: str | None = None) -> set[int]:
        """What the agent perceives: what it holds, and what lies open in its sight."""
        state = self.state
        seen = set(state.subtree(self.id))
        if not self.present:
            return seen
        region = self.sight(extent)
        for entity_id in state.entities:
            thing = state.object(entity_id)
            cells = thing.cells
            if cells and (region is None or not region.isdisjoint(cells)) and thing.accessible:
                seen.add(entity_id)
        return seen

    # --- where an agent may act

    def stances(self, target: int | Location) -> set[Pose]:
        """The poses that count as being at a target for the agent: on a location, inside a room, or reaching an entity."""
        state = self.state
        if kind(state.entities.get(target)) == ROOM:
            floor = state.space.locations(target)
            return {pose for location in floor if state.space.blocker(location) is None for pose in state.space.poses(location)}
        if not isinstance(target, int):
            return set(state.space.poses(target)) if state.space.contains(target) else set()
        cells = state.object(target).cells
        reach = self.shape(REACH)
        zone = state.outdoors.zone
        return {pose for pose in state.space.reaching(cells, reach) if not cells.isdisjoint(zone(pose, reach))}

    def can_reach(self, target_id: int) -> bool:
        """Whether the agent can act on a target from where it stands.

        Nothing closed may enclose the target, and what carries it must be at hand:
        an asset in the front zone or underfoot, a loose item in the front zone, or
        the agent's own hand. An agent off stage touches only what it holds.
        """
        state = self.state
        target = state.entities.get(target_id)
        if target is None or kind(target) == ROOM:
            return False
        thing = state.object(target_id)
        if not self.present:
            return thing.root.id == self.id
        if kind(target) == AGENT:
            return PRESENT.has(target) and (target_id == self.id or state.space.pose(target_id).location in self.front_cells)
        if not thing.accessible:
            return False
        root = thing.root
        if kind(root) == AGENT:
            return root.id == self.id
        if kind(root) == ASSET:
            reached = {*self.front_cells, self.pose.location}
            return not reached.isdisjoint(state.space.locations(root.id))
        pose = state.space.pose(root.id)
        return pose is not None and pose.location in self.front_cells

    # --- where an agent may put objects

    def offered_parts(self, owner_id: int) -> list[int]:
        """Parts of a reachable holder that objects lie on and nothing closed gates, by id."""
        if not self.can_reach(owner_id):
            return []
        return sorted(part.id for part in self.state.object(owner_id).supports if self.state.object(part.id).accessible and not self.state.object(part.id).closed)

    def pick_place_part(self, owner_id: int) -> int | None:
        """The first part a holder offers that has room."""
        return next((part_id for part_id in self.offered_parts(owner_id) if self.state.part(part_id).can_take), None)

    def destination_part(self, position: int | None) -> Entity | None:
        """The part a transfer lands on: the named one, or the one its named holder offers."""
        node = self.state.entities.get(position)
        if kind(node) == PART:
            return node
        part_id = self.pick_place_part(position) if node is not None else None
        return self.state.entities.get(part_id)
