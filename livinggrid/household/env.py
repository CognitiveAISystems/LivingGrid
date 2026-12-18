"""The household environment: a home or office, the transitions that run it, and the actions its agents take."""

from __future__ import annotations

from pathlib import Path

from livinggrid.core.world import Applied, Env, Transition

from .catalog import SceneConfig, load_scene
from .model.agents import (
    PRECONDITION_FAILED,
    RUNNING,
    SUCCEEDED,
    UNSUPPORTED_ACTION,
    Action,
    ActionResult,
)
from .model.house import HouseWorld
from .transitions import household_transitions


class HouseholdEnv(Env):
    """A scene built from a configuration, stepped under its transitions with the actions its agents are given.

    The transitions are every household one unless a narrower list is given; without the clock, house time stands still.
    """

    def __init__(self, config: SceneConfig | str | Path | None = None, state: HouseWorld | None = None, transitions: list[Transition] | None = None) -> None:
        self.config = config if isinstance(config, SceneConfig) else load_scene(str(config or "simple"))
        super().__init__(state, household_transitions() if transitions is None else transitions)

    def step(self, actions: dict[int, Action | None]) -> tuple[dict[int, ActionResult], list[Applied]]:
        """Run one tick with the action each agent takes; report what came of each, and the transitions applied.

        A new action takes the place of the agent's last, `wait` leaves work under way be, and None drops it.
        """
        results: dict[int, ActionResult] = {}
        for agent_id, action in actions.items():
            agent = self.state.agent(agent_id)
            if action is not None and action.verb == "wait" and agent.progress is not None:
                results[agent_id] = SUCCEEDED
                continue
            agent.act(action)
        applied = super().step()
        for agent_id, action in actions.items():
            if action is not None and agent_id not in results:
                results[agent_id] = self._result(agent_id, action, applied)
        return results, applied

    def _result(self, agent_id: int, action: Action, applied: list[Applied]) -> ActionResult:
        """What came of an action: carried out, under way, or refused and why."""
        key = (agent_id, action)
        if any(done.args == key for done in applied):
            return SUCCEEDED
        if self.state.agent(agent_id).progress is not None:
            return RUNNING
        verbs = [transition for transition in self.transitions if getattr(transition, "verb", None) == action.verb]
        if not verbs:
            return UNSUPPORTED_ACTION
        refusals = (transition.refused(self.state, agent_id, action) for transition in verbs)
        return next((refusal for refusal in refusals if refusal is not None), PRECONDITION_FAILED)

    def save(self) -> dict:
        """Everything the house continues from: its state, and the transitions that run it."""
        return {"state": self.state, "transitions": self.transitions}

    @classmethod
    def restore(cls, config: SceneConfig | str | Path | None, bundle: dict) -> HouseholdEnv:
        """Rebuild an environment from a `save()` bundle."""
        return cls(config, state=bundle["state"], transitions=bundle["transitions"])
