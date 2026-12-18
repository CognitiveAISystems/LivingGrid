"""Actions as transitions: carried out within a tick, or worked at over `duration` ticks; and the end of an action."""

from __future__ import annotations

from livinggrid.core.world import Transition
from ..model.agents import ACTION, FALLEN, NOT_REACHABLE, POSTURE, PRECONDITION_FAILED, Action, ActionResult
from ..model.graph import AGENT
from ..model.house import HouseWorld

FINISH = "finish"


class ActionTransition(Transition):
    """An action an agent carries out, at once or over `duration` ticks while it keeps it; its arguments are (agent id, action)."""

    verb: str
    # An agent lying on the floor after a fall can only use its voice until it gets up.
    while_fallen = False
    # The agent must reach the entities its action names; speaking to someone or arriving in a room touches nothing.
    touches = True

    def arguments(self, state: HouseWorld) -> list[tuple[int, Action]]:
        agents = (state.agent(agent.id) for agent in state.of(AGENT) if agent.predicates.get(ACTION) == self.verb)
        return [(agent.id, agent.action) for agent in agents]

    def precondition(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return self.refused(state, agent_id, action) is None

    def refused(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        """Why the action fails now: an agent on the floor only uses its voice, else what the transition refuses."""
        if POSTURE.of(state.entities[agent_id]) == FALLEN and not self.while_fallen:
            return PRECONDITION_FAILED
        return self.refusal(state, agent_id, action)

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        """Why the action cannot be carried out now, or None when it can."""
        if self.touches and not all(state.agent(agent_id).can_reach(entity_id) for entity_id in action.entities()):
            return NOT_REACHABLE
        return None if self.applies(state, agent_id, action) else PRECONDITION_FAILED

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return True

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        """What the action changes; waiting and speech change nothing."""


class Finish(Transition):
    """An agent's action is over once no work on it is under way: carried out, or refused."""

    name = FINISH

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(agent.id,) for agent in state.of(AGENT) if ACTION in agent.predicates]

    def precondition(self, state: HouseWorld, agent_id: int) -> bool:
        return state.agent(agent_id).progress is None

    def effect(self, state: HouseWorld, agent_id: int) -> None:
        state.agent(agent_id).act(None)
