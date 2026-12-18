"""Binary controls of objects: open and shut, on and off, locked and unlocked."""

from __future__ import annotations

from ..model.agents import HANDS_FULL, PRECONDITION_FAILED, Action, ActionResult
from .transition import ActionTransition
from ..model.house import HouseWorld
from ..model.graph import ASSET, kind
from ..model.keys import Property, State
from ..model.objects import HAND_OPERATED, KEYED_LOCK, LOCKED, LOCK_ID, OPEN, OPENABLE


KEY_ID = Property("key_id")
# Has a switch; `powered` holds while it is on.
SWITCHABLE = Property("switchable")
POWERED = State("powered")

class OpenClose(ActionTransition):
    """Open or close a reachable door, lid or drawer that is not locked; a door between rooms lets agents and sight through."""

    duration = 5

    def __init__(self, opening: bool) -> None:
        self.opening = opening
        self.name = "opening" if opening else "closing"
        self.verb = "open" if opening else "close"

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        entity = state.entities.get(action.target)
        if entity is not None and HAND_OPERATED.has(entity) and state.agent(agent_id).hands_full:
            return HANDS_FULL
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        entity = state.entities[action.target]
        return OPENABLE.has(entity) and not LOCKED.has(entity) and OPEN.has(entity) != self.opening

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        opened = state.entities[action.target]
        if self.opening:
            OPEN.set(opened)
        else:
            OPEN.drop(opened)


class SetPower(ActionTransition):
    """Switch a reachable entity on, or off."""

    def __init__(self, powered: bool) -> None:
        self.powered = powered
        self.name = self.verb = "turn_on" if powered else "turn_off"

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        if action.target is None:
            return PRECONDITION_FAILED
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        # A locked appliance is mid-cycle and ignores its switch.
        mid_cycle = kind(target) == ASSET and LOCKED.has(state.object(target.id).bearer(LOCKED))
        return SWITCHABLE.has(target) and POWERED.has(target) != self.powered and not mid_cycle

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        if self.powered:
            POWERED.set(state.entities[action.target])
        else:
            POWERED.drop(state.entities[action.target])


class KeyedLock(ActionTransition):
    """Lock or unlock a `keyed-lock` door or lid with the matching key in hand; locking needs it shut."""

    def __init__(self, verb: str) -> None:
        self.name = self.verb = verb

    def refusal(self, state: HouseWorld, agent_id: int, action: Action) -> ActionResult | None:
        entity = state.entities.get(action.target)
        if entity is None or not KEYED_LOCK.has(entity):
            return PRECONDITION_FAILED
        return super().refusal(state, agent_id, action)

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        entity = state.entities[action.target]
        lock_id = LOCK_ID.of(entity)
        has_key = any(KEY_ID.of(key) == lock_id for key in state.kids(state.agent(agent_id).hands))
        locking = self.verb == "lock"
        return bool(lock_id) and has_key and not (locking and OPEN.has(entity))

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        if self.verb == "lock":
            LOCKED.set(state.entities[action.target])
        else:
            LOCKED.drop(state.entities[action.target])
