"""The tick: each transition breaks off, starts and finishes its work on each argument tuple, then the world is one tick older."""

from __future__ import annotations

from dataclasses import dataclass

from .world import World
from .transition import Transition


@dataclass(frozen=True)
class Applied:
    """A transition whose effect was applied to its arguments on a tick, and the ids of the entities the effect made."""

    tick: int
    name: str
    args: tuple
    made: tuple[int, ...] = ()


class Env:
    """A state advanced one tick at a time by its transitions, in the order given."""

    def __init__(self, state: World, transitions: list[Transition]) -> None:
        self.state = state
        self.transitions = transitions

    def step(self) -> list[Applied]:
        """Run the transitions: drop the work whose arguments or precondition lapsed, apply the effects that are due; return what was applied."""
        state = self.state
        applied = []
        for transition in self.transitions:
            running = state.transitions.setdefault(transition.name, {})
            listed = transition.arguments(state)
            for args in list(running):
                if args not in listed:
                    del running[args]
            for args in listed:
                if not transition.precondition(state, *args):
                    running.pop(args, None)
                    continue
                started = running.setdefault(args, state.tick)
                if state.tick - started >= transition.duration_of(state, *args):
                    first = state.next_id
                    transition.effect(state, *args)
                    running.pop(args, None)
                    applied.append(Applied(state.tick, transition.name, args, tuple(range(first, state.next_id))))
        state.tick += 1
        return applied
