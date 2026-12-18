"""The world at one tick: every entity that exists now, the transitions under way, and how many ticks the world has lived."""

from __future__ import annotations

from dataclasses import dataclass, field

from livinggrid.core.space.base import BaseSpace
from .entity import Entity


@dataclass(kw_only=True)
class World:
    """The entities by id, the space they stand in, the tick, and the tick each transition under way began on, by name, then by arguments."""

    space: BaseSpace
    entities: dict[int, Entity] = field(default_factory=dict)
    tick: int = 0
    # Ids start at 1, so an id is never falsy.
    next_id: int = 1
    transitions: dict[str, dict[tuple, int]] = field(default_factory=dict)

    def add(self, cls, /, **fields) -> Entity:
        """Create an entity of a class under the next id and take it in."""
        entity = cls(id=self.next_id, **fields)
        self.next_id += 1
        self.entities[entity.id] = entity
        return entity

    def remove(self, entity_id: int) -> Entity:
        for running in self.transitions.values():
            for args in list(running):
                if entity_id in args:
                    del running[args]
        return self.entities.pop(entity_id)
