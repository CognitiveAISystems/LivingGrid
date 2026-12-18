"""Transitions: the kinds of change of the world."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .world import World


class Transition(Protocol):
    """A kind of change of the world: its effect applies to arguments its precondition has held on for `duration` ticks."""

    name: str
    duration: int = 0

    def arguments(self, state: World) -> list[tuple]:
        """The argument tuples it can happen to now."""
        raise NotImplementedError

    def precondition(self, state: World, *args) -> bool:
        raise NotImplementedError

    def effect(self, state: World, *args) -> None:
        raise NotImplementedError

    def duration_of(self, state: World, *args) -> int:
        return self.duration
