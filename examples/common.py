"""What the toy domains share: an agent's action as predicates, a step on the grid, the walk to a goal, the view as text."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from livinggrid.core.world import Applied, Entity, Env, Transition, World
from livinggrid.core.space.base import Pose
from livinggrid.core.space.grid import STEPS

# An agent's action: its verb, the entity it names, or the cell it names.
ACTION, TARGET, X, Y = "action", "action-target", "action-x", "action-y"
TICKS = 600


def doing(state: World, verb: str) -> list[tuple]:
    """(agent, target) for each agent whose action is `verb`."""
    return [(entity.id, entity.predicates.get(TARGET)) for entity in state.entities.values() if entity.predicates.get(ACTION) == verb]


def finish(state: World, agent: int) -> None:
    """The agent's action is done; it may take the next one."""
    for key in (ACTION, TARGET, X, Y):
        state.entities[agent].predicates.pop(key, None)


def free(state: World, cell: tuple) -> bool:
    return state.space.contains(cell) and not state.space.entities_at(cell)


def touching(state: World, agent: int, target: int) -> bool:
    return bool(set(state.space.neighbours(state.space.pose(agent).location)) & state.space.locations(target))


def window(state: World, centre: tuple, rx: int, ry: int) -> set[tuple]:
    """The cells of the grid within `rx` columns and `ry` rows of `centre`: what an agent there sees."""
    x, y = centre
    return {(x + dx, y + dy) for dx in range(-rx, rx + 1) for dy in range(-ry, ry + 1) if state.space.contains((x + dx, y + dy))}


class Step(Transition):
    """The agent steps onto the free cell next to it that its action names, facing the way it went."""

    name, duration = "step", 0

    def arguments(self, state: World) -> list[tuple]:
        return [(agent,) for agent, _ in doing(state, self.name)]

    def precondition(self, state: World, agent: int) -> bool:
        facts = state.entities[agent].predicates
        return (facts[X], facts[Y]) in state.space.neighbours(state.space.pose(agent).location) and free(state, (facts[X], facts[Y]))

    def effect(self, state: World, agent: int) -> None:
        facts, (x, y) = state.entities[agent].predicates, state.space.pose(agent).location
        state.space.move(agent, Pose((facts[X], facts[Y]), STEPS.index((facts[X] - x, facts[Y] - y))))
        finish(state, agent)


def aim(state: World, agent: int, goals: set[tuple], action: dict) -> None:
    """Take `action` when standing on a goal cell; otherwise the first step of a shortest walk over free cells to one."""
    facts = state.entities[agent].predicates
    start = state.space.pose(agent).location
    if start in goals:
        facts.update(action)
        return
    came = {start: start}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell in goals:
            while came[cell] != start:
                cell = came[cell]
            facts.update({ACTION: Step.name, X: cell[0], Y: cell[1]})
            return
        for near in state.space.neighbours(cell):
            if near not in came and free(state, near):
                came[near] = cell
                queue.append(near)


def beside(state: World, target: int) -> set[tuple]:
    """The cells next to an entity, from which an agent touches it."""
    return {cell for spot in state.space.locations(target) for cell in state.space.neighbours(spot)}


def line(state: World, entity: Entity) -> str:
    """An entity as a line of text: its name and id, its cell, its predicates."""
    x, y = state.space.pose(entity.id).location
    facts = ", ".join(f"{key}={value}" for key, value in entity.predicates.items())
    return f"{entity.name}#{entity.id} at ({x},{y})" + (f": {facts}" if facts else "")


def run(state: World, transitions: list[Transition], policy: Callable[[World], bool], observe: Callable[[World, list[Applied]], dict]) -> list[dict]:
    """Step the world under `policy` until it reports the goal reached or TICKS pass; a frame per tick with what `observe` adds."""
    env, frames = Env(state, transitions), []
    while state.tick < TICKS:
        reached = policy(state)
        applied = env.step()
        frames.append({
            "tick": state.tick,
            "cells": [[*state.space.pose(entity.id).location, entity.name, state.space.pose(entity.id).facing, entity.predicates.get("health")]
                      for entity in state.entities.values()],
            "events": [event.name for event in applied],
            **observe(state, applied),
        })
        if reached:
            break
    return frames
