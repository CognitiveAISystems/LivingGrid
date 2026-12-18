"""Hands: how items get into and out of them."""

from __future__ import annotations

from ..model.agents import HANDS_FULL, PRECONDITION_FAILED, Action, ActionResult
from .transition import ActionTransition
from livinggrid.core.space import Location
from ..model.house import HouseWorld
from .cleaning import SHARP_DEBRIS, SPILL
from .liquids import LOOSE
from ..model.graph import AGENT, ITEM, PART, kind


class Pickup(ActionTransition):
    """Take a reachable item into a free hand."""

    name = "picking"
    verb = "pickup"
    duration = 20

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        if state.agent(agent_id).hands_full:
            return HANDS_FULL
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        item = state.entities.get(action.target)
        # A substance is poured or scooped; a spill is wiped; shards are brushed up.
        untakeable = (LOOSE, SHARP_DEBRIS, SPILL)
        return kind(item) == ITEM and not any(prop in item.predicates for prop in untakeable)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.move(action.target, state.agent(agent_id).hands)


class Place(ActionTransition):
    """Put a held item on a part, on a holder of parts, or on the floor in front."""

    name = "placing"
    verb = "place"
    duration = 3

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return self._destination(state, agent_id, action) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.move(action.target, self._destination(state, agent_id, action))

    def _destination(self, state: HouseWorld, agent_id: int, action: Action) -> Location | int | None:
        """The floor cell or part id the item would land on."""
        agent = state.agent(agent_id)
        carried, position = action.target, action.position
        if carried not in agent.held:
            return None
        if not isinstance(position, int):
            return self._floor_cell(state, agent_id, position)
        if kind(state.entities.get(position)) == PART:
            own_part = state.parent(position) == carried
            return position if not own_part and state.part(position).can_take else None
        if position == carried:
            return None
        return agent.pick_place_part(position)

    @staticmethod
    def _floor_cell(state: HouseWorld, agent_id: int, cell: Location | None) -> Location | None:
        """The named cell if it is in front and free; unnamed, the first free cell in front."""
        front = state.agent(agent_id).front_cells
        occupied = state.outdoors.standing()
        wanted = front if cell is None else [cell] if cell in front else []
        return next((candidate for candidate in wanted if (candidate not in occupied and state.space.standable(candidate))), None)


class Give(ActionTransition):
    """Hand a held item to a faced agent who has a hand free."""

    name = verb = "give"

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        receiver = state.entities.get(action.position)
        if kind(receiver) != AGENT:
            return PRECONDITION_FAILED
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return action.target in state.agent(agent_id).held and not state.agent(action.position).hands_full

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.move(action.target, state.agent(action.position).hands)
