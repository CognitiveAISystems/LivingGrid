"""A crafting world on the LivingGrid core with a text instruction and a goal check: build a square of stone.

    python examples/crafting.py
"""

from __future__ import annotations

from common import ACTION, TARGET, X, Y, Step, aim, beside, doing, finish, free, line, run, touching, window
from livinggrid.core.world import Applied, Entity, Transition, World
from livinggrid.core.space.base import Pose
from livinggrid.core.space.grid import Grid

INSTRUCTION = "Construct a square using four stone blocks."
WOOD, STONE, PICKAXE, PLACED = "wood", "stone", "pickaxe", "placed"
TABLE_WOOD = 3
AGENT = 1
# The agent sees nine columns by seven rows around itself.
VIEW = (4, 3)


class Chop(Transition):
    """Working a tree next to it for three ticks gives the agent a piece of wood; the tree stays."""

    name, duration = "chop", 3

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, agent: int, tree: int) -> bool:
        return state.entities[tree].name == "tree" and touching(state, agent, tree)

    def effect(self, state: World, agent: int, tree: int) -> None:
        state.entities[agent].predicates[WOOD] += 1
        finish(state, agent)


class PlaceTable(Transition):
    """Three pieces of wood become a table on the free cell next to the agent that its action names."""

    name, duration = "place_table", 0

    def arguments(self, state: World) -> list[tuple]:
        return [(agent,) for agent, _ in doing(state, self.name)]

    def precondition(self, state: World, agent: int) -> bool:
        facts = state.entities[agent].predicates
        return facts[WOOD] >= TABLE_WOOD and free(state, (facts[X], facts[Y]))

    def effect(self, state: World, agent: int) -> None:
        facts = state.entities[agent].predicates
        facts[WOOD] -= TABLE_WOOD
        table = state.add(Entity, name="table")
        state.space.place(table.id, Pose((facts[X], facts[Y])))
        finish(state, agent)


class CraftPickaxe(Transition):
    """At a table, a piece of wood becomes a pickaxe in two ticks."""

    name, duration = "craft_pickaxe", 2

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, agent: int, table: int) -> bool:
        facts = state.entities[agent].predicates
        return state.entities[table].name == "table" and touching(state, agent, table) and facts[WOOD] >= 1 and not facts[PICKAXE]

    def effect(self, state: World, agent: int, table: int) -> None:
        facts = state.entities[agent].predicates
        facts[WOOD] -= 1
        facts[PICKAXE] = True
        finish(state, agent)


class Mine(Transition):
    """With a pickaxe, a stone next to the agent is broken out in four ticks and carried off."""

    name, duration = "mine", 4

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, agent: int, stone: int) -> bool:
        return state.entities[stone].name == "stone" and touching(state, agent, stone) and state.entities[agent].predicates[PICKAXE]

    def effect(self, state: World, agent: int, stone: int) -> None:
        state.entities[agent].predicates[STONE] += 1
        state.space.lift(stone)
        state.remove(stone)
        finish(state, agent)


class PlaceStone(Transition):
    """A carried stone is set down as a block on the free cell next to the agent that its action names."""

    name, duration = "place_stone", 0

    def arguments(self, state: World) -> list[tuple]:
        return [(agent,) for agent, _ in doing(state, self.name)]

    def precondition(self, state: World, agent: int) -> bool:
        facts = state.entities[agent].predicates
        cell = (facts[X], facts[Y])
        return facts[STONE] >= 1 and free(state, cell) and cell in state.space.neighbours(state.space.pose(agent).location)

    def effect(self, state: World, agent: int) -> None:
        facts = state.entities[agent].predicates
        facts[STONE] -= 1
        block = state.add(Entity, name="stone", predicates={PLACED: True})
        state.space.place(block.id, Pose((facts[X], facts[Y])))
        finish(state, agent)


TRANSITIONS = [Step(), Chop(), PlaceTable(), CraftPickaxe(), Mine(), PlaceStone()]
TREES = [(1, 1), (2, 1), (1, 2), (3, 6), (10, 1)]
STONES = [(13, 5), (13, 6), (12, 7), (13, 7), (11, 1)]
# Where the scripted agent builds; the goal check accepts a square anywhere.
SITE = [(7, 3), (8, 3), (7, 4), (8, 4)]


def world() -> World:
    state = World(space=Grid(15, 9))
    for name, cells in (("agent", [(6, 4)]), ("tree", TREES), ("stone", STONES)):
        for cell in cells:
            entity = state.add(Entity, name=name)
            state.space.place(entity.id, Pose(cell))
    state.entities[AGENT].predicates.update({WOOD: 0, STONE: 0, PICKAXE: False})
    return state


def square_built(state: World) -> bool:
    """The goal check of the instruction: four stone blocks fill a 2x2 square somewhere on the map."""
    stones = {state.space.pose(entity.id).location for entity in state.entities.values() if entity.name == "stone"}
    return any({(x + 1, y), (x, y + 1), (x + 1, y + 1)} <= stones for x, y in stones)


def nearest(state: World, name: str) -> int:
    x, y = state.space.pose(AGENT).location
    return min((entity.id for entity in state.entities.values() if entity.name == name and not entity.predicates.get(PLACED)),
               key=lambda id_: abs(state.space.pose(id_).location[0] - x) + abs(state.space.pose(id_).location[1] - y))


def policy(state: World) -> bool:
    """Scripted: wood, a table, a pickaxe, four stones, then the square block by block; True once the goal check holds."""
    facts = state.entities[AGENT].predicates
    if square_built(state):
        return True
    if ACTION in facts:
        return False
    table = any(entity.name == "table" for entity in state.entities.values())
    site = [cell for cell in SITE if not any(state.entities[id_].name == "stone" for id_ in state.space.entities_at(cell))]
    if facts[PICKAXE] and facts[STONE] >= len(site):
        x, y = site[0]
        aim(state, AGENT, set(state.space.neighbours((x, y))), {ACTION: PlaceStone.name, X: x, Y: y})
    elif facts[PICKAXE]:
        stone = nearest(state, "stone")
        aim(state, AGENT, beside(state, stone), {ACTION: Mine.name, TARGET: stone})
    elif table and facts[WOOD]:
        table = nearest(state, "table")
        aim(state, AGENT, beside(state, table), {ACTION: CraftPickaxe.name, TARGET: table})
    elif not table and facts[WOOD] >= TABLE_WOOD:
        x, y = next(cell for cell in state.space.neighbours(state.space.pose(AGENT).location) if free(state, cell) and cell not in SITE)
        facts.update({ACTION: PlaceTable.name, X: x, Y: y})
    else:
        tree = nearest(state, "tree")
        aim(state, AGENT, beside(state, tree), {ACTION: Chop.name, TARGET: tree})
    return False


def observe(state: World, applied: list[Applied]) -> dict:
    """What the agent reads: the instruction, the goal check, and the entities in its view."""
    seen = window(state, state.space.pose(AGENT).location, *VIEW)
    entities = [entity for entity in state.entities.values() if state.space.pose(entity.id).location in seen]
    text = [f"instruction: {INSTRUCTION}", f"tick {state.tick} · view 9x7 · goal check: {square_built(state)}", *(line(state, entity) for entity in entities)]
    return {"seen": sorted(seen), "text": "\n".join(text)}


if __name__ == "__main__":
    frames = run(world(), TRANSITIONS, policy, observe)
    print(frames[-1]["text"])
    print(f"{len(frames)} ticks, events: {sorted({name for frame in frames for name in frame['events']})}")
