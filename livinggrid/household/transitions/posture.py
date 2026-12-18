"""Where an agent is: on a station or on its feet."""

from __future__ import annotations

from livinggrid.core.space import Location, Pose
from ..model.agents import OCCUPIES, PRECONDITION_FAILED, STATION, Action, ActionResult
from ..model.house import HouseWorld
from .transition import ActionTransition
from ..model.graph import PART, kind


class Occupy(ActionTransition):
    """Put the agent on a free cell of a reachable station."""

    name = verb = "occupy"

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        part = state.entities.get(action.target)
        if kind(part) != PART or OCCUPIES.has(state.entities[agent_id]):
            return PRECONDITION_FAILED
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        has_posture = STATION.has(state.entities[action.target])
        return has_posture and free_station_cell(state, action.target, agent_id) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        cell = free_station_cell(state, action.target, agent_id)
        state.relocate(agent_id, Pose(cell, state.space.pose(agent_id).facing))
        OCCUPIES.set(state.entities[agent_id], action.target)


class Vacate(ActionTransition):
    """Step off the occupied station onto a free cell beside it."""

    name = verb = "vacate"

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return _ground_beside(state, agent_id) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        cell = _ground_beside(state, agent_id)
        state.relocate(agent_id, Pose(cell, state.space.pose(agent_id).facing))
        OCCUPIES.drop(state.entities[agent_id])


def _ground_beside(state: HouseWorld, agent_id: int) -> Location | None:
    """The nearest free location beside the station an agent occupies; None when it occupies none."""
    part_id = OCCUPIES.of(state.entities[agent_id])
    if part_id is None:
        return None
    station = state.object(part_id).cells
    beside = {side for location in station for side in state.space.neighbours(location)} - station
    others = state.outdoors.standing(but=agent_id)
    free = {cell for cell in beside if cell not in others and state.space.standable(cell)}
    return _nearest(state, free, state.space.pose(agent_id).location)


def free_station_cell(state: HouseWorld, part_id: int, agent_id: int) -> Location | None:
    """The nearest location of a station no other agent stands on."""
    return _nearest(state, state.object(part_id).cells - state.outdoors.standing(but=agent_id), state.space.pose(agent_id).location)


def _nearest(state: HouseWorld, locations: set, origin: Location) -> Location | None:
    """The location closest to origin, ties broken by location order."""
    distance = state.space.distance_to({origin})
    return min(locations, key=lambda location: (distance(location), location), default=None)

