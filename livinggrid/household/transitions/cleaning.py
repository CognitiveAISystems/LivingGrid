"""Cleaning by hand: scrubbing, wiping up spills, brushing up sharp debris."""

from __future__ import annotations

from .transition import ActionTransition
from ..model.agents import Action
from ..model.house import HouseWorld
from ..model.graph import AGENT, ITEM, PART, kind
from livinggrid.core.world import Entity
from ..model.keys import Property, State


SCRUB_TOOL = Property("scrub-tool")
SHARP_DEBRIS = Property("sharp-debris")
SPILL = Property("spill")
WASHABLE = Property("washable")
DIRTY = State("dirty")

# A substance an object was coated with: soap on a sponge, oil in a pan.
COATED = State("coated")

def needs_washing(item: Entity) -> bool:
    """Whether scrubbing an item would change anything: dirt and a coating both come off."""
    return DIRTY.has(item) or COATED.has(item)


class Rub(ActionTransition):
    """Scrub a washable item, a part, or a face with a held soaped `scrub-tool`."""

    name = "rubbing"
    verb = "rub"
    duration = 40

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        tool = state.agent(agent_id).hand_item
        soaped = tool is not None and SCRUB_TOOL.has(tool) and COATED.of(tool) == "soap"
        if not soaped or tool.id == target.id:
            return False
        if kind(target) == ITEM:
            return not SPILL.has(target) and WASHABLE.has(target) and needs_washing(target)
        return kind(target) in (PART, AGENT)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        target = state.entities[action.target]
        # Washing leaves no state on an agent.
        if kind(target) == AGENT:
            return
        DIRTY.drop(target)
        COATED.drop(target)


class Absorb(ActionTransition):
    """Wipe up a spill with a held `absorbent-tool`."""

    name = "absorbing"
    verb = "rub"
    duration = 40

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        is_spill = SPILL.has(state.entities[action.target])
        return is_spill and state.agent(agent_id).held_with("absorbent-tool") is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.remove(action.target)


class BrushDebris(ActionTransition):
    """Brush `sharp-debris` into a collection part with a held `brush-tool`."""

    name = "debris-sweeping"
    verb = "sweep"
    duration = 10

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        agent = state.agent(agent_id)
        destination = agent.destination_part(action.position)
        is_debris = SHARP_DEBRIS.has(state.entities[action.target])
        return is_debris and destination is not None and agent.held_with("brush-tool") is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        destination = state.agent(agent_id).destination_part(action.position)
        state.move(action.target, destination.id)
