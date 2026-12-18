"""How an agent moves: waiting, turning and stepping."""

from __future__ import annotations

from ..model.agents import BLOCKED, NOT_REACHABLE, OCCUPIES, Action, ActionResult
from ..model.house import HouseWorld
from .transition import ActionTransition


class Wait(ActionTransition):
    """Do nothing; taken while a durative action is under way, it leaves that action be."""

    name = verb = "wait"
    while_fallen = True


class Turn(ActionTransition):
    """Turn to face another way, as the space's motion of this name turns an agent."""

    def __init__(self, verb: str) -> None:
        self.name = self.verb = verb

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.space.move(agent_id, state.space.moves(state.space.pose(agent_id))[self.verb])


class MoveForward(ActionTransition):
    """Step onto the cell ahead, unless something solid or another agent is there; walking off a station vacates it."""

    name = verb = "move_forward"

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        ahead = state.space.moves(state.space.pose(agent_id))[self.verb].location
        if not state.space.is_free(ahead):
            return NOT_REACHABLE
        return BLOCKED if ahead in state.outdoors.standing(but=agent_id) else None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        pose = state.space.moves(state.space.pose(agent_id))[self.verb]
        state.relocate(agent_id, pose)
        OCCUPIES.drop(state.entities[agent_id])
