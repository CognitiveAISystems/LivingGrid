"""A squad world on the LivingGrid core: each ally sees three cells around itself; the scout reports the enemy by message and the squad attacks.

    python examples/squad.py
"""

from __future__ import annotations

from common import ACTION, TARGET, Step, aim, beside, doing, finish, line, run, touching, window
from livinggrid.core.world import Applied, Entity, Transition, World
from livinggrid.core.space.base import Pose
from livinggrid.core.space.grid import Grid

HEALTH, SAY, HEARD = "health", "say", "heard"
FULL, SIGHT = 100, 3
ALLIES = {"marine", "medivac"}
SCOUT, LISTENER = 1, 3
# Where the squad waits for word from the scout.
HOME = (2, 4)


def chebyshev(a: tuple, b: tuple) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def at(state: World, entity: int) -> tuple:
    return state.space.pose(entity).location


def hurt(state: World, target: int, damage: int) -> None:
    """Take `damage` off the target's health; at zero it leaves the map."""
    facts = state.entities[target].predicates
    facts[HEALTH] -= damage
    if facts[HEALTH] <= 0:
        state.space.lift(target)
        state.remove(target)


class Say(Transition):
    """An ally sends a message to the whole squad; every other ally holds it as what it last heard."""

    name, duration = "say", 0

    def arguments(self, state: World) -> list[tuple]:
        return [(agent,) for agent, _ in doing(state, self.name)]

    def precondition(self, state: World, agent: int) -> bool:
        return True

    def effect(self, state: World, agent: int) -> None:
        speaker = state.entities[agent]
        for ally in state.entities.values():
            if ally.name in ALLIES and ally.id != agent:
                ally.predicates[HEARD] = f"{speaker.name}#{agent}: {speaker.predicates[SAY]}"
        finish(state, agent)


class Shoot(Transition):
    """A marine fires at an enemy it sees within three cells: twelve damage every two ticks."""

    name, duration = "shoot", 2

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, marine: int, enemy: int) -> bool:
        return enemy in state.entities and chebyshev(at(state, marine), at(state, enemy)) <= SIGHT

    def effect(self, state: World, marine: int, enemy: int) -> None:
        hurt(state, enemy, 12)


class Bite(Transition):
    """A zergling next to an ally bites it: eight damage a tick."""

    name, duration = "bite", 1

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, zergling: int, ally: int) -> bool:
        return ally in state.entities and touching(state, zergling, ally)

    def effect(self, state: World, zergling: int, ally: int) -> None:
        hurt(state, ally, 8)


class Heal(Transition):
    """The medivac next to a wounded ally gives it back six health a tick."""

    name, duration = "heal", 1

    def arguments(self, state: World) -> list[tuple]:
        return doing(state, self.name)

    def precondition(self, state: World, medivac: int, ally: int) -> bool:
        return ally in state.entities and touching(state, medivac, ally) and state.entities[ally].predicates[HEALTH] < FULL

    def effect(self, state: World, medivac: int, ally: int) -> None:
        facts = state.entities[ally].predicates
        facts[HEALTH] = min(FULL, facts[HEALTH] + 6)


TRANSITIONS = [Step(), Say(), Shoot(), Bite(), Heal()]
UNITS = [("marine", (3, 4)), ("marine", (1, 3)), ("marine", (1, 5)), ("medivac", (0, 4)),
         ("zergling", (12, 3)), ("zergling", (13, 4)), ("zergling", (12, 5)), ("zergling", (13, 6))]
ROCKS = [(6, 1), (6, 2), (7, 6), (7, 7), (10, 0), (10, 8)]


def world() -> World:
    state = World(space=Grid(15, 9))
    for name, cell in UNITS:
        unit = state.add(Entity, name=name, predicates={HEALTH: FULL})
        state.space.place(unit.id, Pose(cell))
    for cell in ROCKS:
        state.space.place(state.add(Entity, name="rock").id, Pose(cell))
    return state


def sees(state: World, agent: int) -> list[Entity]:
    """The entities within the agent's sight: all it knows of the map besides what it hears."""
    seen = window(state, at(state, agent), SIGHT, SIGHT)
    return [entity for entity in state.entities.values() if at(state, entity.id) in seen and entity.id != agent]


def act(state: World, agent: int) -> None:
    """One ally's decision from its own view and what it heard: report the enemy, fall back to the squad, fire at the weakest in sight, or move up."""
    me = state.entities[agent]
    facts = me.predicates
    if facts.get(TARGET) is not None and facts[TARGET] not in state.entities:
        finish(state, agent)
    view = sees(state, agent)
    enemies = [entity for entity in view if entity.name == "zergling"]
    if me.name == "medivac":
        wounded = [entity for entity in view if entity.name in ALLIES and entity.predicates[HEALTH] < FULL]
        ward = min(wounded, key=lambda entity: entity.predicates[HEALTH], default=None)
        follow = ward or min((entity for entity in view if entity.name == "marine"), key=lambda entity: chebyshev(at(state, agent), at(state, entity.id)), default=None)
        if follow:
            aim(state, agent, beside(state, follow.id), {ACTION: Heal.name, TARGET: follow.id} if ward else {})
        return
    if enemies and HEARD not in facts and SAY not in facts:
        x, y = at(state, enemies[0].id)
        facts.update({ACTION: Say.name, SAY: f"{len(enemies)} zerglings near ({x},{y}), attack"})
    elif enemies and SAY in facts and not any(entity.name == "marine" for entity in view):
        aim(state, agent, window(state, HOME, 1, 1), {})
    elif enemies:
        enemy = min(enemies, key=lambda entity: entity.predicates[HEALTH])
        if facts.get(TARGET) != enemy.id:
            aim(state, agent, window(state, at(state, enemy.id), SIGHT, SIGHT), {ACTION: Shoot.name, TARGET: enemy.id})
    elif ACTION not in facts and (agent == SCOUT or HEARD in facts):
        aim(state, agent, {(11, 4)}, {})


def zerglings(state: World) -> None:
    """The enemy's built-in rule: rush the nearest ally in sight and bite it."""
    for entity in [entity for entity in state.entities.values() if entity.name == "zergling"]:
        allies = [ally for ally in sees(state, entity.id) if ally.name in ALLIES]
        if allies and ACTION not in entity.predicates:
            prey = min(allies, key=lambda ally: chebyshev(at(state, entity.id), at(state, ally.id)))
            aim(state, entity.id, beside(state, prey.id), {ACTION: Bite.name, TARGET: prey.id})
        elif entity.predicates.get(TARGET) is not None and entity.predicates[TARGET] not in state.entities:
            finish(state, entity.id)


def policy(state: World) -> bool:
    """Every ally decides alone; True once no zergling is left."""
    for agent in [entity.id for entity in state.entities.values() if entity.name in ALLIES]:
        act(state, agent)
    zerglings(state)
    return not any(entity.name == "zergling" for entity in state.entities.values())


def observe(state: World, applied: list[Applied]) -> dict:
    """The squad's sight for the map, a message in the air, and what one marine reads: itself and what it heard, and the units it sees."""
    allies = [entity.id for entity in state.entities.values() if entity.name in ALLIES]
    seen = set().union(*(window(state, at(state, agent), SIGHT, SIGHT) for agent in allies))
    said = [[*at(state, event.args[0]), state.entities[event.args[0]].predicates[SAY]] for event in applied if event.name == Say.name]
    text = [f"tick {state.tick} · marine#{LISTENER} · sight {SIGHT}"]
    if LISTENER in state.entities:
        others = [f"{entity.name}#{entity.id} at ({at(state, entity.id)[0]},{at(state, entity.id)[1]}): health={entity.predicates[HEALTH]}" for entity in sees(state, LISTENER) if entity.name != "rock"]
        text += [line(state, state.entities[LISTENER]), *others]
    return {"seen": sorted(seen), "said": said, "text": "\n".join(text)}


if __name__ == "__main__":
    frames = run(world(), TRANSITIONS, policy, observe)
    print(frames[-1]["text"])
    print(f"{len(frames)} ticks, events: {sorted({name for frame in frames for name in frame['events']})}")
    print([frame["said"] for frame in frames if frame["said"]])
