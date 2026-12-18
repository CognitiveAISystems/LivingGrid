"""Space: where entities stand, which way they face, and how an entity moves between places."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import NamedTuple

# A point of space as its coordinates; only the space itself reads them.
Location = tuple


class Pose(NamedTuple):
    """Where an entity stands, and which way it faces, numbered as its space numbers facings."""

    location: Location
    facing: int = 0


class BaseSpace(ABC):
    """What the world above asks of space; an implementation alone knows its geometry."""

    # --- entities, by entity id

    @abstractmethod
    def place(self, entity_id: int, pose: Pose, locations: set | None = None) -> None:
        """Stand an entity on its locations, by default the one its pose names."""

    @abstractmethod
    def lift(self, entity_id: int) -> None:
        """Take an entity out of space, if it is there."""

    @abstractmethod
    def move(self, entity_id: int, pose: Pose) -> None:
        """Give a one-location object a new pose."""

    @abstractmethod
    def pose(self, entity_id: int) -> Pose | None:
        """Where an entity stands, or None when it is not in space."""

    @abstractmethod
    def locations(self, entity_id: int) -> frozenset:
        """The locations an entity covers; none when it is not in space."""

    @abstractmethod
    def entities_at(self, location: Location) -> list[int]:
        """The ids of what stands on a location, in the order placed."""

    # --- geometry

    @abstractmethod
    def contains(self, location: Location) -> bool: ...

    @abstractmethod
    def neighbours(self, location: Location) -> list[Location]:
        """The locations one step away."""

    @abstractmethod
    def around(self, location: Location) -> list[Location]:
        """The locations touching this one, corners included."""

    @abstractmethod
    def distance_to(self, goals: set) -> Callable[[Location], int]:
        """Steps to the nearest goal location, with nothing in the way."""

    @abstractmethod
    def poses(self, location: Location) -> list[Pose]:
        """Every pose an entity may take on a location."""

    @abstractmethod
    def moves(self, pose: Pose) -> dict[str, Pose]:
        """The poses one motion away, by the motion's name."""
