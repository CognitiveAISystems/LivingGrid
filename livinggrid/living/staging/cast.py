"""The people of a scene: agents created and placed with their personas, and cast into the scenarios' actor slots."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import replace

from livinggrid.core.world import Entity
from livinggrid.generation import SceneGenerationError
from livinggrid.household.catalog import PersonaDef, PersonaInner, SceneConfig
from livinggrid.household.model.agents import PRESENT, REACH, SIGHT
from livinggrid.household.model.graph import AGENT
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.places import Room

from ..persona import PERSON, SPAWNED_FOR
from livinggrid.scenarios import SCENARIO_REGISTRY, scenario_classes
from ..scenario import Actor, Scenario, ScenarioContext, ScenarioRun


class Cast:
    """Create the scene's people and cast them into the scenarios' actor slots; an agent controlled from outside only into a slot that names it."""

    def __init__(self, state: HouseWorld, config: SceneConfig, rng: random.Random, controlled: set[str]) -> None:
        self._state = state
        self._config = config
        self._rng = rng
        self._controlled = controlled
        # The persona of each person, by body id, filled as they are created.
        self.personas: dict[int, PersonaInner] = {}

    def populate(self) -> list[PersonaDef]:
        """Create the configured agents in their starting rooms, each with its persona if the scene has one; the personas given out, in order."""
        rooms = self._state.house.rooms
        used: set[tuple[int, int]] = set()
        agents: list[Entity] = []
        for ref in self._config.scene.agents:
            room = next((r for r in rooms if r.title == ref.initial_room), None) or next((r for r in rooms if r.entity.name == ref.initial_room), None)
            if room is None:
                raise KeyError(f"Unknown initial_room={ref.initial_room!r} for agent {ref.name!r}")
            cell = self._free_cell(room, used)
            used.add(cell)
            pose = self._rng.choice(self._state.space.poses(cell))
            predicates = {key: value for key, value in ((REACH, ref.reach), (SIGHT, ref.sight)) if value is not None} | ({PERSON: True} if ref.name in self._config.personas else {})
            agents.append(self._state.add_agent(pose, ref.name, predicates, hands=ref.hands))
        people: list[PersonaDef] = []
        for agent in agents:
            if PERSON.has(agent):
                people.append(self._config.personas[agent.name])
                self._attach_persona(agent, people[-1])
        return people

    def assign(self, scenarios: Sequence[type[Scenario] | Scenario]) -> list[ScenarioRun]:
        """Bind the actor slots of the scene's scenarios and its domain's routines to people, least-loaded first.

        A household routine is staged once per eligible person when it is personal, and left out where the house lacks the people it casts.
        """
        # A Scenario instance is used as given: a variant with its own episodes.
        pool = [scenario if isinstance(scenario, Scenario) else scenario() for scenario in scenarios if self._config.scene.labels & set(scenario.scenes)]
        pool += [cls() for cls in scenario_classes(self._config.scene.domain)]
        runs: list[ScenarioRun] = []
        load: dict[int, int] = {}
        for scenario in pool:
            try:
                candidates = tuple(self._eligible(scenario.name, actor) for actor in scenario.actors)
                casts = [[candidate] for candidate in candidates[0]] if self._personal(scenario) else [self._balanced(scenario, candidates, load)]
            except ValueError:
                if scenario.name in SCENARIO_REGISTRY:
                    continue
                raise
            for cast in casts:
                for agent_id in cast:
                    load[agent_id] = load.get(agent_id, 0) + 1
                ctx = ScenarioContext(actors=cast, scenario=scenario, catalog=self._config.catalog, personas=self.personas)
                runs.append(ScenarioRun(scenario=scenario, ctx=ctx, runs_left=scenario.repeats, candidates=candidates))
        return runs

    def _free_cell(self, room: Room, used: set[tuple[int, int]], attempts: int = 2000) -> tuple[int, int]:
        """A random interior cell of the room with nothing on it; the first one when sampling fails."""
        state = self._state
        x_min, y_min, x_max, y_max = room.bounds
        x0, x1, y0, y1 = x_min + 1, x_max - 1, y_min + 1, y_max - 1
        if x0 > x1 or y0 > y1:
            raise ValueError(f"Room {room.id} too small for interior placement")

        def is_free(cell: tuple[int, int]) -> bool:
            return cell not in used and state.space.entities_at(cell) == [room.id]

        for _ in range(attempts):
            cell = (self._rng.randint(x0, x1), self._rng.randint(y0, y1))
            if is_free(cell):
                return cell
        free = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if is_free((x, y))]
        if not free:
            raise SceneGenerationError(f"No free cells to place agent in room_id={room.id}")
        return free[0]

    def _attach_persona(self, person: Entity, definition: PersonaDef) -> None:
        inner = definition.persona
        person.predicates.update(dict.fromkeys(inner.predicates, True))
        self.personas[person.id] = inner
        # Somebody with arrival hours starts off stage; an arrival routine brings them on.
        if inner.presence is not None:
            PRESENT.drop(person)

    @staticmethod
    def _personal(scenario: Scenario) -> bool:
        """Whether this household routine is staged once per eligible person."""
        return (
            scenario.name in SCENARIO_REGISTRY
            and len(scenario.actors) == 1
            and frozenset(prop.owner_role for prop in scenario.props if prop.owner_role is not None) == frozenset({0})
        )

    def _eligible(self, scenario_name: str, actor: Actor) -> tuple[int, ...]:
        """Scene membership by traits and name; presence is checked per pass.

        An agent controlled from outside fills only a slot that names it. A slot naming a person nobody in the scene matches spawns them off stage.
        """
        structural = replace(actor, traits=tuple(trait for trait in actor.traits if trait != PRESENT))
        eligible = tuple(
            sorted(
                agent.id
                for agent in self._state.of(AGENT)
                if (agent.name not in self._controlled or agent.name == structural.name)
                and SPAWNED_FOR.of(agent) in (None, scenario_name)
                and structural.fits(self._state, agent.id)
            )
        )
        if eligible:
            return eligible
        if structural.name is None:
            raise ValueError(f"scenario {scenario_name!r} has no agent matching {actor!r}")
        # An off-stage person only this scenario casts; its episodes bring them on.
        predicates = dict.fromkeys(structural.traits, True) | {PERSON: True, SPAWNED_FOR: scenario_name}
        return (self._state.add_agent(None, structural.name, predicates).id,)

    @staticmethod
    def _balanced(scenario: Scenario, candidates: tuple[tuple[int, ...], ...], load: dict[int, int]) -> list[int]:
        """One distinct agent per slot, least-loaded first."""
        cast: list[int] = []
        for slot, eligible in enumerate(candidates):
            free = sorted((agent_id for agent_id in eligible if agent_id not in cast), key=lambda agent_id: (load.get(agent_id, 0), agent_id))
            if not free:
                raise ValueError(f"scenario {scenario.name!r} has no distinct agent matching {scenario.actors[slot]!r}")
            cast.append(free[0])
        return cast
