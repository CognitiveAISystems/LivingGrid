"""Objects of the house as the state shows them: where an object is, what shuts it in, what lies on it, and what a part takes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from livinggrid.core.space import Location, Pose
from livinggrid.core.world import Entity
from ..catalog import AssetDef, ItemDef, PartSpec
from .graph import AGENT, ASSET, OUTDOORS, HOUSE, ITEM, PART, ROOM, kind
from .keys import Property, State

if TYPE_CHECKING:
    from .house import HouseWorld

# The places objects stand in: the outdoors, the house, a room.
PLACES = (OUTDOORS, HOUSE, ROOM)
# A flat ceiling against degenerate loops; a part that holds few objects says how many in its `capacity`.
PART_LIMIT = 50
CAPACITY = Property("capacity", PART_LIMIT)
# An agent on stage; off stage it has no place and takes no part in what happens.
PRESENT = State("present")
# An object belongs to a person through the predicate `<name>'s`: a shared bed carries one for each.
OWNED = "'s"
# The part that opens its holder, a cupboard's or a box's, and holds what opening is about.
LID = "lid"
OPENABLE = Property("openable")
HAND_OPERATED = Property("hand-operated")
KEYED_LOCK = Property("keyed-lock")
LOCK_ID = Property("lock_id")
OPEN = State("open")
LOCKED = State("locked")

LID_PREDICATES = (OPEN, LOCKED, OPENABLE, HAND_OPERATED, KEYED_LOCK, LOCK_ID)
# An asset an agent walks through while it stands open: a door.
PASSAGE = Property("passage")
# A wall-mounted asset hangs over the floor and never stands in anybody's way.
WALL_MOUNTED = Property("wall")
# An asset as high as the wall: nothing hangs on the wall behind it.
TALL = Property("tall")


class Object:
    """An object of the house — an asset, an item, a part, an agent — read through the state; it keeps nothing of its own."""

    def __init__(self, state: HouseWorld, entity_id: int) -> None:
        self.state = state
        self.id = entity_id

    @property
    def entity(self) -> Entity:
        return self.state.entities[self.id]

    @property
    def pose(self) -> Pose | None:
        return self.state.space.pose(self.id)

    @property
    def type(self) -> str:
        """The object's type without the predicate modifiers its name leads with: `book_shelf` of `fiction_book_shelf`."""
        entity = self.entity
        name = entity.name
        head, _, rest = name.partition("_")
        while rest and head in entity.predicates:
            name = rest
            head, _, rest = name.partition("_")
        return name

    @property
    def definition(self) -> AssetDef | ItemDef:
        """The catalog definition the object was built from; an item's variants are among its predicates."""
        entity, catalog = self.entity, self.state.catalog
        if kind(entity) == ASSET:
            return catalog.asset(entity.name)
        variants = [variant for variant in catalog.items[entity.name].properties.variants if variant in entity.predicates]
        return catalog.item("_".join([*variants, entity.name]))

    @property
    def owners(self) -> set[str]:
        """The people the object belongs to, by name."""
        return {key.removesuffix(OWNED) for key in self.entity.predicates if key.endswith(OWNED)}

    def claim(self, name: str) -> None:
        """Give the object to one more person."""
        self.entity.predicates[name + OWNED] = True

    # --- where it is

    @property
    def grounded(self) -> bool:
        """Whether the object stands on its own: in a room, or outdoors."""
        parent = self.state.parents.get(self.id)
        return parent is None or kind(self.state.entities[parent]) in PLACES

    @property
    def holder(self) -> Entity | None:
        """What the object rests on or in: the holder of its part, or its parent; none when it stands on its own."""
        if self.grounded:
            return None
        state = self.state
        parent = state.entities[state.parents[self.id]]
        return state.entities[state.parents[parent.id]] if kind(parent) == PART else parent

    @property
    def root(self) -> Entity:
        """The outermost object the object belongs to, standing on its own: an asset, a loose item or an agent."""
        entity_id = self.id
        while not Object(self.state, entity_id).grounded:
            entity_id = self.state.parents[entity_id]
        return self.state.entities[entity_id]

    @property
    def enclosing_asset(self) -> tuple[Entity, Entity] | None:
        """The asset the object sits in and the asset's part that holds it."""
        last_part = None
        for ancestor in self.state.ancestors(self.id):
            if kind(ancestor) == PART:
                last_part = ancestor
            elif kind(ancestor) == ASSET:
                return (ancestor, last_part) if last_part is not None else None
        return None

    @property
    def cells(self) -> set:
        """The locations the object covers, which is where its root stands; none for an agent off stage."""
        if self.id not in self.state.entities:
            return set()
        root = self.root
        if kind(root) == AGENT and not PRESENT.has(root):
            return set()
        return set(self.state.space.locations(root.id))

    @property
    def cell(self) -> Location | None:
        """One representative location of the object: an asset answers with its anchor."""
        root = self.root if self.id in self.state.entities else None
        if kind(root) == ASSET:
            return Asset(self.state, root.id).anchor
        return min(self.cells, default=None)

    @property
    def floor_cell(self) -> Location | None:
        """The location the object lies on, when it lies on the floor."""
        pose = self.pose
        return pose.location if pose is not None and self.grounded else None

    @property
    def room(self) -> int | None:
        """The room the object is in: the room of its root; none outdoors."""
        place = self.state.parents.get(self.root.id)
        return place if place is not None and kind(self.state.entities[place]) == ROOM else None

    @property
    def rooms(self) -> set[int]:
        """The rooms the object's locations lie in: two for a door, or a body standing in a doorway."""
        return set().union(*(self.state.space.rooms_at(location) for location in self.cells))

    # --- what shuts it in, and what opens it

    @property
    def gates(self) -> list[int]:
        """Closed lids and parts between the object and the open air, innermost first.

        A shut lid gates only the parts behind it, which keeps an oven's burners usable
        while its shelf stays shut in.
        """
        gates: list[int] = []
        chain = [self.entity, *self.state.ancestors(self.id)]
        for index, node in enumerate(chain):
            if kind(node) != PART:
                continue
            if index > 0 and OPENABLE.has(node) and not OPEN.has(node):
                gates.append(node.id)
            lid = Part(self.state, node.id).behind
            if lid is not None and not OPEN.has(lid):
                gates.append(lid.id)
        return gates

    @property
    def accessible(self) -> bool:
        """Whether nothing closed stands between the object and the open air."""
        return not self.gates

    @property
    def lid(self) -> Entity | None:
        """What opens the object: the object itself when it opens, like a drawer or a door, else its lid."""
        if OPENABLE.has(self.entity):
            return self.entity
        return next((part for part in self.state.kids(self.id, PART) if part.name == LID), None)

    @property
    def is_open(self) -> bool:
        """Whether the object opens and stands open."""
        lid = self.lid
        return lid is not None and OPEN.has(lid)

    @property
    def closed(self) -> bool:
        """Whether the object opens and stands shut."""
        lid = self.lid
        return lid is not None and not OPEN.has(lid)

    @property
    def predicates(self) -> dict:
        """The object's predicates with what its lid keeps: a cabinet reads as open while its lid is."""
        lid = self.lid
        if lid is None or lid is self.entity:
            return self.entity.predicates
        return self.entity.predicates | {key: value for key, value in lid.predicates.items() if key in LID_PREDICATES}

    def bearer(self, key: str) -> Entity:
        """The entity that keeps a predicate of the object: its lid for what a lid holds, else itself."""
        lid = self.lid if key in LID_PREDICATES else None
        return self.entity if lid is None else lid

    # --- what lies on it

    @property
    def contents(self) -> list[Entity]:
        """Items on a part, or on any part of an asset or item."""
        state = self.state
        if kind(self.entity) == PART:
            return state.kids(self.id, ITEM)
        return [item for part in state.kids(self.id, PART) for item in state.kids(part.id, ITEM)]

    @property
    def supports(self) -> list[Entity]:
        """The parts of the object that items lie on: all but its lid."""
        return [part for part in self.state.kids(self.id, PART) if part.name != LID]

    def part_with(self, predicate: str, value=None) -> int | None:
        """The id of the object's part carrying a predicate, of this value when one is given."""
        parts = self.state.kids(self.id, PART)
        return next((part.id for part in parts if predicate in part.predicates and value in (None, part.predicates[predicate])), None)


class Part(Object):
    """A part as a place items lie on: what room it has, what its catalog spec lets on, and whether its holder's lid shuts it in."""

    @property
    def can_take(self) -> bool:
        """Whether the part has room left."""
        part = self.state.entities.get(self.id)
        return kind(part) == PART and len(self.state.kids(self.id, ITEM)) < CAPACITY.of(part)

    def accepts(self, item_type: str) -> bool:
        """Whether the part takes one more item of this type by its catalog allow-list."""
        return self.can_take and item_type in self.spec.items

    @property
    def spec(self) -> PartSpec:
        """The catalog spec the part was built from: the holder's spec of that type, in the part's order."""
        state, part = self.state, self.entity
        holder = state.entities[state.parent(self.id)]
        # A lid or an agent's hands comes of what its holder is and has no spec of its own.
        if part.name == LID or kind(holder) == AGENT:
            return PartSpec(type=part.name)
        order = [sibling.id for sibling in state.kids(holder.id, PART) if sibling.name == part.name].index(self.id)
        return [spec for spec in Object(state, holder.id).definition.parts if spec.type == part.name][order]

    @property
    def behind(self) -> Entity | None:
        """The lid the part is shut in behind: its holder's, for every part of an item and for the asset parts the catalog puts behind it."""
        holder = self.state.entities[self.state.parent(self.id)]
        lid = Object(self.state, holder.id).lid
        if kind(lid) != PART or lid.id == self.id:
            return None
        return lid if kind(holder) == ITEM or self.spec.behind_lid else None

    @property
    def inside(self) -> bool:
        """Whether what lies on the part is put away inside its holder: a drawer, a basin, the bottom of a bag."""
        return self.state.catalog.parts[self.entity.name].inside


class Asset(Object):
    """An asset: where it is anchored, whether it hangs on the wall or reaches up to it, and whether it is a door agents pass through."""

    @property
    def anchor(self) -> Location:
        return self.pose.location

    @property
    def wall_mounted(self) -> bool:
        return WALL_MOUNTED.has(self.entity)

    @property
    def tall(self) -> bool:
        return TALL.has(self.entity)

    @property
    def passage(self) -> bool:
        return PASSAGE.has(self.entity)

    @property
    def passes(self) -> bool:
        """Whether agents and sight go through it now: a door between rooms while it stands open."""
        return self.passage and self.is_open
