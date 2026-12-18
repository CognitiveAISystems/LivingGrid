"""The living environment: a household scene with its people and their routines."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from random import Random

from livinggrid.core.world import Applied, Transition
from livinggrid.generation import Generator, ProceduralFurnisher, ProceduralLayout, draw_assets
from livinggrid.household.catalog import PersonaInner, SceneConfig
from livinggrid.household.env import HouseholdEnv
from livinggrid.household.model.agents import (
    BLOCKED,
    RUNNING,
    UNSUPPORTED_ACTION,
    Action,
    ActionResult,
)
from livinggrid.household.model.graph import AGENT
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.places import START
from livinggrid.household.transitions.clock import CLOCK
from livinggrid.household.transitions.transition import FINISH

from .director import Director
from .intents import VERBS, Intent, IntentStep, Navigator
from .scenario import Scenario, ScenarioRun
from .staging.cast import Cast
from .staging.prop_master import PropMaster

GENERATOR = Generator(ProceduralLayout(), ProceduralFurnisher())


@dataclass
class StepResult:
    """What a tick came to: the events seen on it, the tick reached, and what came of each action."""

    events: list[Applied]
    tick: int
    action_results: dict[int, ActionResult]


class LivingGrid(HouseholdEnv):
    """A generated scene where some agents are controlled from outside and a Director runs everybody else; intents step one action a tick."""

    def __init__(self, config: SceneConfig | str | Path | None = None, state: HouseWorld | None = None, transitions: list[Transition] | None = None) -> None:
        super().__init__(config, state, transitions)
        self.navigator = Navigator()
        # What reset builds the house with; a drawn house stands in for the procedural one.
        self.generator = GENERATOR
        # None until reset: a hand-built scene runs only the agents it is given actions for.
        self.director: Director | None = None
        # The agents controlled from outside, which the Director leaves alone.
        self.controlled: set[int] = set()
        # The scenario or persona each staged object came from, by id.
        self.origins: dict[int, str] = {}
        self._seed: int | None = None
        self._rng: Random | None = None

    def reset(
        self,
        seed: int | None = 42,
        scenarios: Sequence[type[Scenario] | Scenario] = (),
        *,
        controlled: Sequence[str] = (),
        start: datetime = START,
        director_factory: Callable[[list[ScenarioRun], dict[int, PersonaInner]], Director] | None = None,
    ) -> HouseWorld:
        """Stage the scene and start the Director: the layout with the assets scenarios ask for, its people and their belongings, each scenario cast and its props bound.

        `controlled` names the agents controlled from outside; by default the scene's first agent. `start` is the house's time at the first tick.
        """
        self._seed = seed
        self._rng = Random(seed)
        rng = Random(seed)
        assets = draw_assets(self.config, rng)
        PropMaster.order(assets, self.config, scenarios)
        self.state = self.generator.generate(self.config, assets, rng, start)
        names = set(controlled) or {self.config.scene.agents[0].name}
        self.origins = {}
        cast = Cast(self.state, self.config, self._rng, names)
        props = PropMaster(self.state, self.config, self._rng, self.origins)
        for persona in cast.populate():
            props.equip(persona)
        runs = cast.assign(scenarios)
        props.stage(runs)
        for run in runs:
            run.new_pass()
        self.controlled = {agent.id for agent in self.state.of(AGENT) if agent.name in names}
        self.director = director_factory(runs, cast.personas) if director_factory is not None else Director(runs, cast.personas)
        self.director.update(self.state, self._rng)
        return self.state

    def step(self, actions: dict[int, Action | Intent | None]) -> StepResult:
        """Advance one tick: the actions given plus whatever the Director has the others do, each intent resolved into this tick's action."""
        if self.director is not None:
            actions = actions | self.director.npc_actions(self.state, self.controlled)
        steps: dict[int, IntentStep] = {}
        results: dict[int, ActionResult] = {}
        for agent_id, given in actions.items():
            if isinstance(given, Action):
                steps[agent_id] = IntentStep(given, terminal=True)
            elif given is not None:
                verb = VERBS.get(given.verb)
                step = UNSUPPORTED_ACTION if verb is None else verb(self.state, self.navigator, given, agent_id)
                if isinstance(step, IntentStep):
                    steps[agent_id] = step
                else:
                    results[agent_id] = step
        # An agent whose intent took no action this tick drops the one it had.
        taken, applied = super().step({agent_id: steps[agent_id].action if agent_id in steps else None for agent_id in actions})
        events = [done for done in applied if done.name not in (CLOCK, FINISH)]
        self._inherit(events)
        for agent_id, step in steps.items():
            result = taken[agent_id]
            keeps_going = result.status == "succeeded" and not step.terminal
            # An intent that bumps into a passer-by keeps going; its navigator gives way next tick.
            gives_way = isinstance(actions[agent_id], Intent) and result == BLOCKED
            results[agent_id] = RUNNING if keeps_going or gives_way else result
        if self.director is not None:
            self.director.update(self.state, self._rng, events)
        return StepResult(events, self.state.tick, results)

    def _inherit(self, events: list[Applied]) -> None:
        """Pass a thing's origin on to what was made of it: its halves, slices, shell, helpings or shards."""
        for event in events:
            if not event.made:
                continue
            sources = [event.args[1].target] if isinstance(event.args[-1], Action) else list(event.args)
            origin = next((self.origins[source] for source in sources if source in self.origins), None)
            if origin is not None:
                self.origins.update(dict.fromkeys(event.made, origin))

    def save(self) -> dict:
        """Everything a run continues from: the house, the Director, who is controlled, where staged objects came from, and the random stream."""
        return super().save() | {"director": self.director, "controlled": self.controlled, "origins": self.origins, "rng_state": self._rng.getstate(), "seed": self._seed}

    @classmethod
    def restore(cls, config: SceneConfig | str | Path | None, bundle: dict) -> LivingGrid:
        """Rebuild an environment from a `save()` bundle and continue its run."""
        env = super().restore(config, bundle)
        env.director = bundle["director"]
        env.controlled = bundle["controlled"]
        env.origins = bundle["origins"]
        env._seed = bundle["seed"]
        env._rng = Random()
        env._rng.setstate(bundle["rng_state"])
        return env
