"""Coming and going: an agent arrives in a room from off stage, and leaves again."""

from __future__ import annotations

from .transition import ActionTransition
from ..model.agents import Action, PRESENT, OCCUPIES
from ..model.house import HouseWorld
from ..model.graph import ROOM, kind


class Arrive(ActionTransition):
    """Bring an off-stage agent on, onto the first free interior cell of the room it names by id."""

    name = verb = "arrive"
    touches = False

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        if PRESENT.has(state.entities[agent_id]) or kind(state.entities.get(action.target)) != ROOM:
            return False
        return state.room(action.target).entry(but=agent_id) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        cell = state.room(action.target).entry(but=agent_id)
        PRESENT.set(state.entities[agent_id])
        state.relocate(agent_id, state.space.poses(cell)[0])


class Leave(ActionTransition):
    """Take an agent off stage; it keeps its last cell and gives up its station."""

    name = verb = "leave"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return PRESENT.has(state.entities[agent_id])

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        agent = state.entities[agent_id]
        PRESENT.drop(agent)
        OCCUPIES.drop(agent)
