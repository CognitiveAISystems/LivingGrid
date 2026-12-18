"""People: the agents cast by their traits, what belongs to them, and the agenda they follow when no episode owns them."""

from __future__ import annotations

from livinggrid.household.catalog import PersonaInner
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, ITEM
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.keys import Property

from .intents import Intent

# A body with a persona, cast by its traits.
PERSON = Property("person")
# The scenario that spawned a body off stage, the one scenario that casts it.
SPAWNED_FOR = Property("spawned_for")


def owned(state: HouseWorld, agent_id: int, thing_type: str) -> int | None:
    """The asset or item of a type that belongs to this person."""
    name = state.entities[agent_id].name
    things = [*state.of(ASSET), *state.of(ITEM)]
    return next((thing.id for thing in things if name in state.object(thing.id).owners and state.object(thing.id).type == thing_type), None)


def find_target_id(state: HouseWorld, agent_id: int, *, asset_type: str, room_type: str | None = None) -> int | None:
    """The asset of a type this person claims, else the first one of that type."""
    claimed = owned(state, agent_id, asset_type)
    if claimed is not None:
        return claimed
    for asset in state.of(ASSET):
        room = state.entities.get(state.object(asset.id).room)
        if asset.name == asset_type and (room_type is None or (room is not None and room.name == room_type)):
            return asset.id
    return None


# Activities a person stays put for once they have reached the place.
DWELL_ACTIVITIES = frozenset({"sleep", "work"})


class AgendaController:
    """Send each present person to the asset their current schedule block names.

    The schedule never moves anybody on or off stage: presence belongs to the arrival
    and departure routines, which read the persona's presence windows themselves.
    """

    def __init__(self, personas: dict[int, PersonaInner]) -> None:
        self.personas = personas

    def intent_for(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        persona = self.personas.get(agent_id)
        if persona is None or not PRESENT.has(state.entities[agent_id]):
            return None
        block = next((b for b in persona.schedule if state.outdoors.within((b.window.start, b.window.end))), None)
        if block is None:
            return None
        target_id = find_target_id(state, agent_id, asset_type=block.asset, room_type=block.room)
        if target_id is None:
            return None
        if not state.agent(agent_id).faces(target_id):
            return Intent("go_to", target=target_id)
        return Action("wait") if block.activity in DWELL_ACTIVITIES else None
