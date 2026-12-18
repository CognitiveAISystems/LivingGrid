"""The graph of the state: what each entity hangs off, one relation apiece, kept as a predicate of the entity."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from livinggrid.core.world import Entity, World

# What sort of entity it is.
KIND = "kind"
OUTDOORS, HOUSE, ROOM, ASSET, PART, ITEM, AGENT = "outdoors", "house", "room", "asset", "part", "item", "agent"

# What an entity hangs off, one relation apiece, by id: a part is part of its holder,
# an item lies on a part, everything else stands in a room, the house or the outdoors.
PART_OF, ON, IN = "part_of", "on", "in"
RELATIONS = (PART_OF, ON, IN)


def kind(entity) -> str | None:
    """The kind of an entity; None for no entity."""
    return None if entity is None else entity.predicates[KIND]


@dataclass(kw_only=True)
class GraphWorld(World):
    """A state whose entities hang off one another: a part is `part_of` its holder, an item lies `on` a part, all else stands `in` its place.

    The relation is the entity's predicate; `parents` and `children` index it, each parent's children in the order they came.
    """

    parents: dict[int, int] = field(default_factory=dict)
    children: dict[int, list[int]] = field(default_factory=dict)

    def add(self, cls, /, parent: int | None = None, **fields) -> Entity:
        """Create an entity, under a parent if one is given."""
        entity = super().add(cls, **fields)
        self.children[entity.id] = []
        if parent is not None:
            self.link(entity.id, parent)
        return entity

    def link(self, entity_id: int, parent: int | None) -> None:
        """Hang an entity, with what is under it, off a new parent, or off none."""
        predicates = self.entities[entity_id].predicates
        for relation in RELATIONS:
            predicates.pop(relation, None)
        old = self.parents.pop(entity_id, None)
        if old is not None:
            self.children[old].remove(entity_id)
        if parent is not None:
            predicates[self._relation(entity_id, parent)] = parent
            self.parents[entity_id] = parent
            self.children[parent].append(entity_id)

    def _relation(self, entity_id: int, parent: int) -> str:
        """How an entity hangs off its parent, told by what the two are."""
        if self.entities[entity_id].predicates[KIND] == PART:
            return PART_OF
        return ON if self.entities[parent].predicates[KIND] == PART else IN

    def parent(self, entity_id: int) -> int | None:
        return self.parents.get(entity_id)

    def kids(self, entity_id: int, kind: str | None = None) -> list[Entity]:
        """The children of an entity, of one kind when it is given."""
        kids = [self.entities[child_id] for child_id in self.children.get(entity_id, ())]
        return kids if kind is None else [child for child in kids if child.predicates[KIND] == kind]

    def subtree(self, entity_id: int) -> list[int]:
        """An entity and everything under it, by id."""
        return [entity_id, *(below for child_id in self.children[entity_id] for below in self.subtree(child_id))]

    def ancestors(self, entity_id: int) -> Iterator[Entity]:
        """What an entity hangs off, innermost first."""
        parent = self.parents.get(entity_id)
        while parent is not None:
            yield self.entities[parent]
            parent = self.parents.get(parent)

    def remove(self, entity_id: int) -> list[Entity]:
        """Delete an entity with everything under it; return what was deleted."""
        removed = self.subtree(entity_id)
        parent = self.parents.get(entity_id)
        if parent is not None:
            self.children[parent].remove(entity_id)
        for removed_id in removed:
            self.parents.pop(removed_id, None)
            del self.children[removed_id]
        return [super(GraphWorld, self).remove(removed_id) for removed_id in removed]
