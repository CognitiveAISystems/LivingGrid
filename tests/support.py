"""Test harness: the only module that knows LivingGrid internals."""

from __future__ import annotations

import functools
import logging
import pickle

from livinggrid import Episode, LivingGrid, Priority, Scenario
from livinggrid.core.space import Pose
from livinggrid.household.catalog import load_scene
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LID
from livinggrid.household.model.places import START, TITLE
from livinggrid.household.model.space import HouseGrid
from livinggrid.renderer import Renderer
from livinggrid.renderer.layout import cell_lines
from livinggrid.living.intents import Intent
from livinggrid.living.persona import PERSON
from livinggrid.scenarios import SCENARIO_REGISTRY

SCENE = load_scene("simple")
CATALOG = SCENE.catalog

__all__ = ["Action", "Episode", "Intent", "Priority", "Scenario"]


class Sim:
    """An environment under test, driven and inspected through stable names."""

    def __init__(self, env, scene: str | None = None) -> None:
        self.env = env
        self.scene = scene
        self.events: list = []
        # (scenario name, reached its goal) for every episode that has ended.
        self.episodes: list[tuple[str, bool]] = []
        if env.director is not None:
            env.director.on_finish.append(self._record_episode)

    def _record_episode(self, request, episode, state) -> None:
        scenario = self.env.director.runs[request.run_index].scenario
        self.episodes.append((scenario.name, episode.done_tick is not None))

    @property
    def state(self) -> HouseWorld:
        return self.env.state

    @property
    def robot(self) -> int:
        return next(agent.id for agent in self.state.of(AGENT) if agent.name == "robot")

    def room(self, title: str) -> int:
        """The id of the room the house plan calls by this title."""
        return next(room.id for room in self.state.house.rooms if room.title == title)

    # --- driving

    def step(self, command=None):
        """Advance one tick with the robot's command and return its result."""
        result = self.env.step({self.robot: command})
        self.events.extend(result.events)
        return result.action_results.get(self.robot)

    def run(self, command, max_ticks: int = 3000):
        """Repeat one command until it stops running; return its final result."""
        for _ in range(max_ticks):
            result = self.step(command)
            if result is None or result.status != "running":
                return result
        raise AssertionError(f"{command} still running after {max_ticks} ticks")

    def wait(self, ticks: int) -> None:
        for _ in range(ticks):
            self.step(Action("wait"))

    def wait_for(self, name: str, max_ticks: int, **data):
        """Wait until a transition of this name is applied and return its event."""
        for _ in range(max_ticks):
            found = self.seen(name, **data)
            if found:
                return found[-1]
            self.step(Action("wait"))
        raise AssertionError(f"no {name} {data} within {max_ticks} ticks")

    def seen(self, name: str, agent: int | None = None, target: int | None = None) -> list:
        """Transitions of this name applied: by an agent's action, or on a target, the action's or the thing it ran on."""

        def fits(event) -> bool:
            action = event.args[-1] if isinstance(event.args[-1], Action) else None
            subject = action.target if action is not None else event.args[0]
            return event.name == name and (agent is None or (action is not None and event.args[0] == agent)) and target in (None, subject)

        return [event for event in self.events if fits(event)]

    def saved_copy(self) -> Sim:
        """A second environment rebuilt from this one's pickled save bundle."""
        bundle = pickle.loads(pickle.dumps(self.env.save()))
        return Sim(type(self.env).restore(self.scene, bundle), self.scene)

    # --- inspection

    def entity(self, entity_id: int):
        return self.state.entities.get(entity_id)

    def predicates(self, entity_id: int) -> dict:
        return self.state.entities[entity_id].predicates

    def lid(self, entity_id: int) -> int:
        """What opens an entity: its lid, or the entity itself."""
        return self.state.object(entity_id).lid.id

    def name_of(self, entity_id: int) -> str:
        return self.state.entities[entity_id].name

    def exists(self, entity_id: int) -> bool:
        return entity_id in self.state.entities

    def parent(self, entity_id: int) -> str | None:
        return self.state.parent(entity_id)

    def holder(self, item_id: int) -> str | None:
        """What an item rests on or in: the holder of its part, or its direct parent."""
        holder = self.state.object(item_id).holder
        return holder.id if holder is not None else None

    def held(self, agent_id: int | None = None) -> list[str]:
        return self.state.agent(agent_id or self.robot).held

    def parts(self, owner_id: int) -> list[str]:
        return [part.id for part in self.state.kids(owner_id, PART)]

    def part(self, owner_id: int, name: str | None = None) -> str:
        """The owner's part whose type or properties carry `name`; unnamed, the first one things lie on."""
        for part in self.state.kids(owner_id, PART):
            if (name is None and part.name != LID) or name == part.name or name in part.predicates:
                return part.id
        raise KeyError(f"{owner_id} has no part {name!r}")

    def contents(self, entity_id: int) -> list[str]:
        """Items directly on a part, or on any part of an owner."""
        return [item.id for item in self.state.object(entity_id).contents]

    def assets(self, asset_type: str | None = None) -> list[str]:
        return sorted(asset.id for asset in self.state.of(ASSET) if asset_type in (None, asset.name))

    def items(self, item_type: str | None = None) -> list[str]:
        return sorted(item.id for item in self.state.of(ITEM) if item_type in (None, item.name))

    def rooms(self) -> list[str]:
        """The rooms by the titles the house plan gives them."""
        return sorted(room.title for room in self.state.house.rooms)

    def agents(self) -> list[str]:
        return [agent.id for agent in self.state.of(AGENT)]

    def person(self, agent_id: int) -> str | None:
        agent = self.state.entities[agent_id]
        return agent.name if PERSON in agent.predicates else None

    def present(self, agent_id: int) -> bool:
        return PRESENT.has(self.state.entities[agent_id])

    def cell(self, agent_id: int | None = None) -> tuple[int, int]:
        return self.state.space.pose(agent_id or self.robot).location

    def direction(self, agent_id: int | None = None) -> int:
        return self.state.space.pose(agent_id or self.robot).facing

    def rooms_of(self, agent_id: int | None = None) -> set[str]:
        return {self.state.entities[room_id].predicates[TITLE] for room_id in self.state.space.rooms_at(self.cell(agent_id))}

    def room_of(self, entity_id: int) -> int | None:
        return self.state.object(entity_id).room

    def footprint(self, asset_id: int) -> set[tuple[int, int]]:
        return set(self.state.space.locations(asset_id))

    def accepted_types(self, part_id: int) -> list[str]:
        return self.state.part(part_id).spec.items

    def can_reach(self, target_id: int, agent_id: int | None = None) -> bool:
        return self.state.agent(agent_id or self.robot).can_reach(target_id)

    def sees(self, target_id: int, agent_id: int | None = None) -> bool:
        return target_id in self.state.agent(agent_id or self.robot).perceived()

    def tick(self) -> int:
        return self.state.tick

    def routine_results(self) -> list[dict]:
        """One row per household routine the scene casts: how often it started, and how often it reached its goal."""
        director = self.env.director
        names = sorted({run.scenario.name for run in director.runs if run.scenario.name in SCENARIO_REGISTRY})
        started = [name for name, _ in self.episodes] + [scenario.name for scenario, _ in director.active_pairs()]
        return [{"scenario": name, "starts": started.count(name), "successes": self.episodes.count((name, True))} for name in names]

    def busy_actors(self) -> list[list[str]]:
        """The cast of every episode active right now."""
        return [sorted(episode.required_agents) for _, episode in self.env.director.active_pairs()]

    def snapshot(self) -> list:
        """A comparable picture of every entity: identity, kind, place and state."""
        space = self.state.space
        rows = [
            (type(node).__name__, node.id, node.name, self.state.parent(node.id), sorted(node.predicates.items(), key=str))
            for node in self.state.entities.values()
        ]
        placed = [entity_id for entity_id in self.state.entities if space.pose(entity_id) is not None]
        rows += [("placed", entity_id, sorted(space.locations(entity_id)), space.pose(entity_id).facing) for entity_id in placed]
        return sorted(rows, key=str)

    def picture(self):
        """The scene drawn as a pygame surface, 32 pixels to a cell."""
        return Renderer().render(self.state, zones=[self.robot])

    def tooltip(self, cell: tuple[int, int]) -> list[str]:
        """The inspector's lines for a cell: what stands there and what it carries."""
        return [text for _, text, _ in cell_lines(self.state, cell, str)]

    # --- building

    def add_asset(self, asset_type: str, cell: tuple[int, int], w: int = 1, h: int = 1, properties=(), **states) -> str:
        """Stand an asset with its top-left corner on a cell."""
        cells = {(cell[0] + dx, cell[1] + dy) for dx in range(w) for dy in range(h)}
        asset = self.state.add_asset(asset_type, cell, cells, properties=properties)
        self.state.update(asset.id, states)
        return asset.id

    def add_agent(self, name: str, cell: tuple[int, int], direction: int = 0, hands: int = 2) -> int:
        return self.state.add_agent(Pose(cell, direction), name, {}, hands=hands).id

    def spawn(self, item_type: str, on: str | None = None, cell: tuple[int, int] | None = None, properties=(), **states) -> str:
        """Create an item on a part, on an owner's first part, or on a floor cell."""
        if on is None:
            where = cell
        else:
            where = on if kind(self.state.entities[on]) == PART else self.part(on)
        item = self.state.add_item(item_type, where, properties=properties)
        self.state.update(item.id, states)
        return item.id

    def hold(self, item_type: str, agent_id: int | None = None, properties=(), **states) -> str:
        """Create an item directly in an agent's hand."""
        item = self.state.add_item(item_type, self.state.agent(agent_id or self.robot).hands, properties=properties)
        self.state.update(item.id, states)
        return item.id

    def teleport(self, cell: tuple[int, int], direction: int = 0, agent_id: int | None = None) -> None:
        self.state.relocate(agent_id or self.robot, Pose(cell, direction))


def micro_world(
    rooms: dict[str, tuple[int, int, int, int]],
    robot: tuple[int, int],
    doors: tuple[tuple[int, int], ...] = (),
    openings: tuple[tuple[int, int], ...] = (),
) -> Sim:
    """A hand-built scene: rooms are floor rectangles (x0, y0, x1, y1), walled all round.

    Neighbouring rooms share a one-cell wall; a door or an opening replaces one of its cells.
    """
    width = max(x1 for _, _, x1, _ in rooms.values()) + 2
    height = max(y1 for _, _, _, y1 in rooms.values()) + 2
    grid = HouseGrid(width, height)
    for number, (x0, y0, x1, y1) in enumerate(rooms.values(), 1):
        grid.add_room(number, {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)})
    for cell in doors:
        grid.add_doorway({cell})
    for cell in openings:
        grid.add_doorway({cell}, door=False)
    grid.raise_walls()
    state = HouseWorld(space=grid, catalog=CATALOG)
    state.add_rooms([(name, {TITLE: name}) for name in rooms], START)
    for cell in doors:
        state.add_asset("door", cell, {cell})
    state.add_agent(Pose(robot, 0), "robot", {}, hands=1)
    return Sim(LivingGrid(SCENE, state))


def held_by(state: HouseWorld, agent_id: int) -> list[str]:
    return state.agent(agent_id).held


def rests_on(state: HouseWorld, item_id: int) -> str | None:
    """The asset or item whose part an item lies on."""
    part = state.entities.get(state.parent(item_id))
    return state.parent(part.id) if kind(part) == PART else None


def make_env(scene: str, seed: int, scenarios=(), fresh: bool = False) -> Sim:
    """A generated scene with its residents and routines; a scene without chosen scenarios is generated once and handed out as a restored copy."""
    if scenarios or fresh:
        env = LivingGrid(scene)
        env.reset(seed=seed, scenarios=scenarios)
        return Sim(env, scene)
    return Sim(LivingGrid.restore(scene, pickle.loads(_generated(scene, seed)[0])), scene)


def generation_warnings(scene: str, seed: int) -> tuple[str, ...]:
    """The warnings generating a scene logged."""
    return _generated(scene, seed)[1]


@functools.cache
def _generated(scene: str, seed: int) -> tuple[bytes, tuple[str, ...]]:
    """A scene's save bundle and the warnings its generation logged."""
    records: list[logging.LogRecord] = []
    handler = logging.Handler(logging.WARNING)
    handler.emit = records.append
    logging.getLogger().addHandler(handler)
    try:
        env = LivingGrid(scene)
        env.reset(seed=seed)
    finally:
        logging.getLogger().removeHandler(handler)
    return pickle.dumps(env.save()), tuple(record.getMessage() for record in records)
