"""The voice: words said and called out, and wordless sounds."""

from __future__ import annotations

from .transition import ActionTransition
from ..model.agents import Action, PRESENT
from ..model.house import HouseWorld


class Voice(ActionTransition):
    """Say `action.text`, to `action.target` when one is named, or make a wordless sound; it carries as far as `loudness`."""

    while_fallen = True
    touches = False

    def __init__(self, verb: str, loudness: str, words: bool) -> None:
        self.name = self.verb = verb
        self.loudness = loudness
        self.words = words

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return bool(action.text) if self.words else PRESENT.has(state.entities[agent_id])
