"""The state of a house: what rests on what, where it all stands among the rooms, and the clock."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from livinggrid.core.space import Location, Pose
from .space import HouseGrid
from livinggrid.core.world import Entity
from .agents import ARM, EXTENTS, EYES, HANDS, REACH, SIGHT, Agent, offsets
from .objects import CAPACITY, LID, LID_PREDICATES, PASSAGE, PRESENT, TALL, WALL_MOUNTED, Asset, Object, Part, OPENABLE
from .places import EPOCH, TIME, Outdoors, House, Room
from .graph import AGENT, ASSET, OUTDOORS, HOUSE, ITEM, KIND, PART, ROOM, GraphWorld

if TYPE_CHECKING:
    from ..catalog import Catalog


@dataclass(kw_only=True)
class HouseWorld(GraphWorld):
    """The outdoors, the house and its rooms, assets, loose items and agents.

    What stands on its own stands in its room, or in the outdoors, and alone has a place in space;
    everything else hangs off what carries it and covers that object's locations.
    """

    space: HouseGrid
    # The types the house is built from; a part's allow-list is read here.
    catalog: Catalog
    by_kind: dict[str, list[Entity]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.space.passes = self._passes

    def _passes(self, entity_id: int) -> bool:
        """Whether an object that may stop agents and sight lets them through: a door between rooms while it stands open."""
        return self.asset(entity_id).passes

    def add(self, kind: str, /, parent: int | None = None, name: str = "", predicates: dict | None = None) -> Entity:
        """Create an entity of a kind, under a parent if one is given."""
        entity = super().add(Entity, parent, name=name, predicates={KIND: kind, **(predicates or {})})
        self.by_kind.setdefault(kind, []).append(entity)
        return entity

    def add_rooms(self, rooms: list[tuple[str, dict]], start: datetime) -> None:
        """Make the rooms the grid numbered from 1, by type and predicates, then the house and the outdoors they stand in, its clock set to `start`."""
        made = [self.add(ROOM, name=name, predicates=predicates) for name, predicates in rooms]
        house = self.add(HOUSE, self.add(OUTDOORS, predicates={TIME: int((start - EPOCH).total_seconds())}).id)
        for room in made:
            self.link(room.id, house.id)

    # --- the world read through its views

    @property
    def outdoors(self) -> Outdoors:
        """The outdoors: everything round the house, and its clock."""
        return Outdoors(self, self.of(OUTDOORS)[0].id)

    @property
    def house(self) -> House:
        return self.outdoors.house

    def room(self, room_id: int) -> Room:
        return Room(self, room_id)

    def object(self, entity_id: int) -> Object:
        """An object, read through the state."""
        return Object(self, entity_id)

    def asset(self, asset_id: int) -> Asset:
        return Asset(self, asset_id)

    def part(self, part_id: int) -> Part:
        """A part as a place objects lie on, read through the state."""
        return Part(self, part_id)

    def agent(self, agent_id: int) -> Agent:
        """An agent, read through the state."""
        return Agent(self, agent_id)

    # --- building and editing: the parent and the place in space change together

    def _stand(self, entity_id: int, room_id: int | None) -> None:
        """Stand an object in its room, or in the outdoors."""
        place = self.outdoors.id if room_id is None else room_id
        if self.parents.get(entity_id) != place:
            self.link(entity_id, place)

    def of(self, kind: str) -> list[Entity]:
        """Every entity of a kind, in the order they were added."""
        return self.by_kind.get(kind, [])

    def add_asset(self, asset_type: str, anchor: Location, cells: set, properties: Iterable[str] | None = None, facing: int = 1) -> Entity:
        """Stand an asset of a catalog type on its cells, in the room of its anchor; a door, in the first room of its doorway.

        `facing` is where its front looks; by default down, the way the catalog's width runs along its back.

        It keeps its compound type name. What does not let agents by is solid; a shut door stops sight as well, other assets are seen and reached over.
        """
        definition = self.catalog.asset(asset_type)
        predicates = definition.starting(self.catalog.split_asset(asset_type)[1], properties)
        if definition.tall:
            predicates[TALL] = True
        solid = not definition.passable and WALL_MOUNTED not in predicates
        asset = self.add(ASSET, name=asset_type, predicates=predicates)
        self.space.place(asset.id, Pose(anchor, facing), cells, solid, solid and PASSAGE in predicates)
        self._stand(asset.id, min(self.space.rooms_at(anchor), default=None))
        self._add_parts(asset, definition.parts)
        return asset

    def add_item(self, item_type: str, where: int | Location, properties: Iterable[str] | None = None) -> Entity:
        """Add an item of a catalog type on a part, in a hand, or on a floor cell; a compound type's modifiers become predicates."""
        definition = self.catalog.item(item_type)
        base, modifiers = self.catalog.split_item(item_type)
        item = self.add(ITEM, name=base, predicates=definition.starting(modifiers, properties))
        self.move(item.id, where)
        self._add_parts(item, definition.parts)
        return item

    def _add_parts(self, holder: Entity, specs: list) -> None:
        """Give an object the parts its catalog definition declares, in order; one that opens gets its lid first, which takes over what opening is about.

        An object without parts has nothing to shut in, so it opens itself: the door between two rooms.
        """
        if OPENABLE.has(holder) and specs:
            opens = {key: holder.predicates.pop(key) for key in LID_PREDICATES if key in holder.predicates}
            self.add(PART, holder.id, name=LID, predicates=opens)
        for spec in specs:
            self.add(PART, holder.id, name=spec.type, predicates=spec.starting(self.catalog.parts[spec.type].openable))

    def add_agent(self, pose: Pose | None, name: str, predicates: dict, hands: int = 2) -> Entity:
        """Create an agent on a pose or off stage, with the specified hand capacity."""
        predicates = {REACH: ARM, SIGHT: EYES} | predicates
        # A shape that does not read fails here, where the agent is made, before any tick asks for it.
        offsets(predicates[REACH])
        if predicates[SIGHT] not in EXTENTS:
            offsets(predicates[SIGHT])
        agent = self.add(AGENT, name=name, predicates=predicates)
        self.add(PART, agent.id, name=HANDS, predicates={CAPACITY: hands})
        if pose is not None:
            PRESENT.set(agent)
            self.space.place(agent.id, pose)
            self._stand(agent.id, min(self.space.rooms_at(pose.location), default=None))
        else:
            PRESENT.drop(agent)
            self._stand(agent.id, None)
        return agent

    def move(self, item_id: int, where: int | Location) -> None:
        """Move an item, with what is on it, onto a part or onto a floor location."""
        self.space.lift(item_id)
        if isinstance(where, int):
            self.link(item_id, where)
            return
        self.space.place(item_id, Pose(where))
        self._stand(item_id, self.space.room(where))

    def relocate(self, agent_id: int, pose: Pose) -> None:
        """Stand an agent on a pose; in a doorway it stays in the room it came from."""
        self.space.lift(agent_id)
        self.space.place(agent_id, pose)
        if not self.space.is_passage(pose.location):
            self._stand(agent_id, self.space.room(pose.location))

    def remove(self, item_id: int) -> None:
        """Delete an item with everything on and in it."""
        for entity in super().remove(item_id):
            self.space.lift(entity.id)
            self.by_kind[entity.predicates[KIND]].remove(entity)

    def update(self, entity_id: int, states: dict) -> None:
        """Set states of an entity, each on the entity that keeps it; a state of no value is taken off."""
        for key, value in states.items():
            predicates = self.object(entity_id).bearer(key).predicates
            if value is None:
                predicates.pop(key, None)
            else:
                predicates[key] = value
