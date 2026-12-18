"""The keys of an entity's predicates: what the catalog gives a type, and what transitions change."""

from __future__ import annotations

from livinggrid.core.world import Entity


class Key(str):
    """A key of `entity.predicates`, read with the value it has when the entity does not hold it."""

    default: bool | int | str | None

    def __new__(cls, name: str, default: bool | int | str | None = None) -> Key:
        key = super().__new__(cls, name)
        key.default = default
        return key

    def has(self, entity: Entity) -> bool:
        return self in entity.predicates

    def of(self, entity: Entity) -> bool | int | str | None:
        return entity.predicates.get(self, self.default)


class Property(Key):
    """A fact the catalog gives a type, what it can do or what it is; transitions only read it."""


class State(Key):
    """A fact transitions change; a flag holds while the entity has it and is dropped when it stops."""

    def set(self, entity: Entity, value: bool | int | str = True) -> None:
        entity.predicates[str(self)] = value

    def drop(self, entity: Entity) -> None:
        entity.predicates.pop(self, None)
