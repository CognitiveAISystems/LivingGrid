"""Walking: the shortest routes between stances, and the navigator that steps an agent along them."""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from itertools import islice

from livinggrid.core.space import Location, Pose
from livinggrid.core.world import Entity
from livinggrid.household.model.agents import (
    NOT_REACHABLE,
    PRESENT,
    SUCCEEDED,
    Action,
    ActionResult,
)
from livinggrid.household.model.graph import AGENT
from livinggrid.household.model.house import HouseWorld


def _steps(state: HouseWorld, others: set[Location]) -> Callable[[Pose], list[Pose]]:
    """The poses one motion away, treating other bodies as obstacles."""
    walkable = state.house.walkable

    def neighbours(stance: Pose) -> list[Pose]:
        moved = state.space.moves(stance).values()
        return [pose for pose in moved if pose.location == stance.location or (pose.location not in others and walkable(pose.location))]

    return neighbours


def route(state: HouseWorld, agent_id: int, starts: Iterable[Pose], goals: set[Pose]) -> list[Pose] | None:
    """The shortest sequence of poses from a start to a goal, round the other bodies."""
    distance = state.space.distance_to({pose.location for pose in goals})
    neighbours = _steps(state, state.outdoors.standing(but=agent_id))
    return shortest_path(starts, goals, neighbours, lambda pose: distance(pose.location))


def path_length_to_face(state: HouseWorld, agent_id: int, target: int | Location) -> int | None:
    """The shortest step count to a stance at a target, or None when there is no route."""
    goals = state.agent(agent_id).stances(target)
    if not goals or not PRESENT.has(state.entities[agent_id]):
        return None
    start = state.space.pose(agent_id)
    if start in goals:
        return 0
    path = route(state, agent_id, [start], goals)
    return None if path is None else len(path) - 1


def reachable_stances(state: HouseWorld, agent_id: int) -> set[Pose]:
    """Every stance the agent can walk to from where it stands, round the other bodies."""
    neighbours = _steps(state, state.outdoors.standing(but=agent_id))
    start = state.space.pose(agent_id)
    seen = {start}
    queue = deque([start])
    while queue:
        for neighbour in neighbours(queue.popleft()):
            if neighbour not in seen:
                seen.add(neighbour)
                queue.append(neighbour)
    return seen


def path_length_facing_to_facing(state: HouseWorld, src: int | Location, dst: int | Location, agent_id: int) -> int | None:
    """The shortest step count between a stance at one target and a stance at another."""
    agent = state.agent(agent_id)
    src_goals, dst_goals = agent.stances(src), agent.stances(dst)
    if not src_goals or not dst_goals:
        return None
    if src_goals & dst_goals:
        return 0
    path = route(state, agent_id, src_goals, dst_goals)
    return None if path is None else len(path) - 1


def nearest_to_face(state: HouseWorld, agent_id: int, targets: Iterable[int]) -> int | None:
    """The closest target with a route to it; distance ties go to the lowest id."""
    owners: dict[Pose, list[int]] = {}
    for target in targets:
        for stance in state.agent(agent_id).stances(target):
            owners.setdefault(stance, []).append(target)
    if not owners or not PRESENT.has(state.entities[agent_id]):
        return None
    neighbours = _steps(state, state.outdoors.standing(but=agent_id))
    reached = nearest_goals(state.space.pose(agent_id), set(owners), neighbours)
    return min((target for stance in reached for target in owners[stance]), default=None)


def shortest_path(starts: Iterable, goals: set, neighbours: Callable, heuristic: Callable) -> list | None:
    """The shortest path from any start to any goal, every step costing one (A*)."""
    came_from: dict[Hashable, Hashable | None] = {}
    cost: dict[Hashable, int] = {}
    frontier: list[tuple[int, int, Hashable]] = []
    counter = 0
    for start in starts:
        if start in cost:
            continue
        came_from[start] = None
        cost[start] = 0
        heapq.heappush(frontier, (heuristic(start), counter, start))
        counter += 1
    while frontier:
        _, _, current = heapq.heappop(frontier)
        if current in goals:
            path = [current]
            while came_from[path[-1]] is not None:
                path.append(came_from[path[-1]])
            return path[::-1]
        for neighbour in neighbours(current):
            tentative = cost[current] + 1
            if tentative < cost.get(neighbour, 10**9):
                came_from[neighbour] = current
                cost[neighbour] = tentative
                counter += 1
                heapq.heappush(frontier, (tentative + heuristic(neighbour), counter, neighbour))
    return None


def nearest_goals(start: Hashable, goals: set, neighbours: Callable) -> list:
    """The goals the fewest steps away; a goal reached is never a corridor to another."""
    distance = {start: 0}
    queue = deque([start])
    reached: list = []
    best: int | None = None
    while queue:
        current = queue.popleft()
        if best is not None and distance[current] > best:
            break
        if current in goals:
            best = distance[current]
            reached.append(current)
            continue
        for neighbour in neighbours(current):
            if neighbour not in distance:
                distance[neighbour] = distance[current] + 1
                queue.append(neighbour)
    return reached


@dataclass(frozen=True)
class IntentStep:
    """One physical step toward an intent, and whether its success completes the intent."""

    action: Action
    terminal: bool


@dataclass(slots=True)
class _Plan:
    """A route an agent has committed to walking."""

    goals: frozenset[Pose]
    path: deque[Pose]  # path[0] is where the agent stands now
    last_stance: Pose | None = None


class Navigator:
    """Walk agents toward targets one step at a time, keeping a committed route per agent."""

    def __init__(self) -> None:
        self._plans: dict[int, _Plan] = {}

    def next_step(self, state: HouseWorld, agent_id: int, target: int | Location) -> IntentStep | ActionResult:
        """The next step toward a target; SUCCEEDED once there, NOT_REACHABLE with no route."""
        if not PRESENT.has(state.entities[agent_id]):
            return NOT_REACHABLE
        goals = state.agent(agent_id).stances(target)
        stance = state.space.pose(agent_id)
        if not goals or stance in goals:
            self._plans.pop(agent_id, None)
            return SUCCEEDED if stance in goals else NOT_REACHABLE
        path = self._follow(state, agent_id, stance, goals)
        if path is None:
            found = route(state, agent_id, [stance], goals)
            if not found or len(found) < 2:
                self._plans.pop(agent_id, None)
                return NOT_REACHABLE
            path = deque(found)
            self._plans[agent_id] = _Plan(goals=frozenset(goals), path=path)
        plan = self._plans[agent_id]
        stalled = plan.last_stance == stance
        plan.last_stance = stance
        blocker = _body_at(state, agent_id, path[1].location)
        # A committed route outlives a passer-by, so its next cell can hold a body.
        # Right of way goes to the lower id, so exactly one of two head-on agents
        # gives way; a body that has not moved off by the next tick is walked round.
        if blocker is not None and (agent_id > blocker.id or stalled):
            return self._give_way(state, agent_id, stance, goals)
        return self._emit(state, path, goals)

    def step_onto(self, state: HouseWorld, location: Location) -> Action:
        """The action that takes a body one cell forward along its route: a shut door on it is opened first."""
        door_id = state.space.blocker(location)
        return Action("move_forward") if door_id is None else Action("open", target=state.object(door_id).lid.id)

    def _give_way(self, state: HouseWorld, agent_id: int, stance: Pose, goals: set[Pose]) -> IntentStep:
        """Route around the body; with no way round, back off one free cell."""
        found = route(state, agent_id, [stance], goals)
        if found and len(found) >= 2:
            path = deque(found)
            self._plans[agent_id] = _Plan(goals=frozenset(goals), path=path, last_stance=stance)
            return self._emit(state, path, goals)
        self._plans.pop(agent_id, None)
        aside = self._free_neighbour(state, agent_id, stance)
        retreat = None if aside is None else route(state, agent_id, [stance], state.agent(agent_id).stances(aside))
        if not retreat or len(retreat) < 2:
            return IntentStep(Action("wait"), terminal=False)
        return IntentStep(self._derive_action(state, retreat[0], retreat[1]), terminal=False)

    def _follow(self, state: HouseWorld, agent_id: int, stance: Pose, goals: set[Pose]) -> deque[Pose] | None:
        """The committed route if it still applies, else None to force a search."""
        plan = self._plans.get(agent_id)
        if plan is None or plan.goals != goals:
            return None
        if plan.path[0] != stance:
            # Either the last step landed and the route moves on, or the agent is off it.
            if len(plan.path) < 2 or plan.path[1] != stance:
                return None
            plan.path.popleft()
        if len(plan.path) < 2:
            return None
        # Geometry only: a body along the route is a passer-by and no reason to replan.
        if not all(state.house.walkable(pose.location) for pose in islice(plan.path, 1, None)):
            return None
        return plan.path

    def _emit(self, state: HouseWorld, path: deque[Pose], goals: set[Pose]) -> IntentStep:
        action = self._derive_action(state, path[0], path[1])
        terminal = path[1] in goals and action.verb in state.space.moves(path[0])
        return IntentStep(action, terminal)

    def _derive_action(self, state: HouseWorld, current: Pose, following: Pose) -> Action:
        if current.location != following.location:
            return self.step_onto(state, following.location)
        return Action(next(name for name, pose in state.space.moves(current).items() if pose == following))

    def _free_neighbour(self, state: HouseWorld, agent_id: int, stance: Pose) -> Location | None:
        """The lowest location beside the agent that it can step aside onto."""
        others = state.outdoors.standing(but=agent_id)
        beside = state.space.neighbours(stance.location)
        return min((location for location in beside if location not in others and state.space.standable(location)), default=None)


def _body_at(state: HouseWorld, agent_id: int, location: Location) -> Entity | None:
    others = (other for other in state.of(AGENT) if other.id != agent_id and PRESENT.has(other))
    return next((other for other in others if state.space.pose(other.id).location == location), None)
