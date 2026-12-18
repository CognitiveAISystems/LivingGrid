"""Sustained occupations: the agent is busy with an object for a real duration.

An occupation changes nothing but the agent's time. One with a physical result
(a cooked meal, a printed page) is a mechanic of its own.
"""

from __future__ import annotations

from ..model.agents import Action, PRESENT
from .transition import ActionTransition
from ..model.house import HouseWorld
from ..model.graph import ITEM, kind
from ..model.keys import Property, State
from .switches import POWERED


VACUUM_TOOL = Property("vacuum-tool")
# `activity:<name>` on the item or asset the occupation is done with.
ACTIVITY = State("activity")

# Activity name to seconds.
ACTIVITIES = {
    "binning": 4 * 60,
    "brushing": 2 * 60,
    "shopping": 20 * 60,
    "showering": 10 * 60,
    "soldering": 10 * 60,
    "reading": 20 * 60,
    "sketching": 20 * 60,
    "knitting": 20 * 60,
    "studying": 30 * 60,
    "playing": 30 * 60,
    "discussing": 30 * 60,
    "watching": 45 * 60,
    "sleeping": 6 * 60 * 60,
}


class Activity(ActionTransition):
    """Use a held or reachable object that affords one named activity."""

    verb = "use"

    def __init__(self, name: str, seconds: int) -> None:
        self.name = name
        self.duration = seconds

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return ACTIVITY.of(state.entities[action.target]) == self.name


class Inspect(ActionTransition):
    """Read an item's fine print, its `label` state, by examining it for a while."""

    name = "inspecting"
    verb = "inspect"
    duration = 5

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return kind(state.entities[action.target]) == ITEM


class Vacuum(ActionTransition):
    """Work a room's floor from inside it with a running vacuum cleaner in hand."""

    name = "vacuuming"
    verb = "vacuum"
    duration = 60
    # A room is stood in, not touched.
    touches = False

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        in_room = PRESENT.has(state.entities[agent_id]) and action.target in state.space.rooms_at(state.space.pose(agent_id).location)
        return in_room and running_vacuum(state, agent_id)


def running_vacuum(state: HouseWorld, agent_id: int) -> bool:
    """Whether the agent holds a vacuum cleaner that is switched on."""
    held = state.kids(state.agent(agent_id).hands)
    return any(VACUUM_TOOL.has(item) and POWERED.has(item) for item in held)
