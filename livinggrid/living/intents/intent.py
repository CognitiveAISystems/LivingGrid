"""Intents: goals an agent pursues over many ticks, and the verbs that resolve each into its next step."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from livinggrid.core.space import Location
from livinggrid.household.model.agents import (
    OCCUPIES,
    PRECONDITION_FAILED,
    PRESENT,
    RUNNING,
    SUCCEEDED,
    Action,
    ActionResult,
)
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import OPEN, OPENABLE
from livinggrid.household.transitions.activity import running_vacuum
from livinggrid.household.transitions.cleaning import WASHABLE, needs_washing
from livinggrid.household.transitions.food import HALF
from livinggrid.household.model.agents import STATION
from livinggrid.household.transitions.posture import free_station_cell
from livinggrid.household.transitions.switches import POWERED, SWITCHABLE

from .navigation import IntentStep, Navigator, nearest_to_face


@dataclass(frozen=True)
class Intent:
    """A goal pursued over many ticks: a verb, what it is aimed at, and who or what else it involves."""

    verb: str
    target: int | Location | None = None
    receiver: int | None = None  # agent id
    text: str | None = None
    # place uses this item, or the held one the target will take when omitted.
    item: int | None = None
    # arrive and leave name a room by its title or type, as the scene does.
    room: str | None = None


# Resolves one intent of one agent into its next step, or into a result when it is over.
Verb = Callable[[HouseWorld, Navigator, Intent, int], IntentStep | ActionResult]


def go_to(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> IntentStep | ActionResult:
    if intent.target is None:
        return PRECONDITION_FAILED
    return nav.next_step(state, agent_id, intent.target)


def approach(state: HouseWorld, nav: Navigator, agent_id: int, target: int | Location) -> IntentStep | ActionResult:
    """Walk toward a target as preparation for something else: arriving does not end the intent."""
    step = nav.next_step(state, agent_id, target)
    if isinstance(step, IntentStep):
        return IntentStep(step.action, terminal=False)
    return RUNNING if step.status == "succeeded" else step


Step = IntentStep | ActionResult


def stow_part(state: HouseWorld, agent_id: int, item_id: int | None = None) -> int | None:
    """A compatible part within reach for a held item, else the nearest one anywhere."""
    agent = state.agent(agent_id)
    held_id = item_id if item_id is not None else next(iter(agent.held), None)
    held = state.entities.get(held_id)
    if held is None or not PRESENT.has(state.entities[agent_id]):
        return None
    for asset_id in agent.at_hand:
        for part_id in agent.offered_parts(asset_id):
            if state.part(part_id).accepts(held.name):
                return part_id
    parts = state.of(PART)
    candidates = sorted(s.id for s in parts if state.part(s.id).accepts(held.name))
    return nearest_to_face(state, agent_id, candidates)


def _preparatory(step: Step) -> Step:
    """A step that is only a stage of a longer intent."""
    return IntentStep(step.action, terminal=False) if isinstance(step, IntentStep) else step


def at(state: HouseWorld, agent_id: int, entity_id: int) -> bool:
    """Whether the body can act on an entity, or stands on or right before its cells."""
    agent = state.agent(agent_id)
    if not PRESENT.has(state.entities[agent_id]):
        return False
    if agent.can_reach(entity_id):
        return True
    cells = state.object(entity_id).cells
    return state.space.pose(agent_id).location in cells or not cells.isdisjoint(agent.front_cells)


def approach_then(state: HouseWorld, nav: Navigator, agent_id: int, target_id: int, final: Action) -> Step:
    """Open the containers a target sits in, outermost first, walk up to it, then act."""
    gates = state.object(target_id).gates
    if gates:
        outermost = gates[-1]
        if at(state, agent_id, outermost):
            return IntentStep(Action("open", target=outermost), terminal=False)
        return approach(state, nav, agent_id, outermost)
    if at(state, agent_id, target_id):
        return IntentStep(final, terminal=True)
    return approach(state, nav, agent_id, target_id)


def reach_and(action_type: str) -> Verb:
    """The verb that walks up to an existing target, opening what it sits in, and applies one action."""

    def verb(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
        if intent.target not in state.entities:
            return PRECONDITION_FAILED
        return approach_then(state, nav, agent_id, intent.target, Action(action_type, target=intent.target))

    return verb


def switch(desired: bool) -> Verb:
    """The verb that switches the target on or off."""

    def verb(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
        entity = state.entities.get(intent.target)
        if entity is None or not SWITCHABLE.has(entity):
            return PRECONDITION_FAILED
        if POWERED.has(entity) == desired:
            return SUCCEEDED
        return approach_then(state, nav, agent_id, entity.id, Action("turn_on" if desired else "turn_off", target=entity.id))

    return verb


def open_close(desired: bool) -> Verb:
    """The verb that opens or shuts the target by what opens it: its door, its lid, or itself."""

    def verb(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
        door = state.object(intent.target).lid if intent.target in state.entities else None
        if door is None or not OPENABLE.has(door):
            return PRECONDITION_FAILED
        if OPEN.has(door) == desired:
            return SUCCEEDED
        return approach_then(state, nav, agent_id, door.id, Action("open" if desired else "close", target=door.id))

    return verb


def consume(action_type: str) -> Verb:
    """The verb that eats or drinks an item in hand, or walks up to it first."""

    def verb(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
        if kind(state.entities.get(intent.target)) != ITEM:
            return PRECONDITION_FAILED
        final = Action(action_type, target=intent.target)
        if intent.target in state.agent(agent_id).held:
            return IntentStep(final, terminal=True)
        return approach_then(state, nav, agent_id, intent.target, final)

    return verb


def room_ids(state: HouseWorld, name: str | None) -> list[int]:
    """The rooms of a title or type, or all rooms when unnamed."""
    return sorted(room.id for room in state.house.rooms if name in (None, room.title, room.entity.name))


def arrive(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Come on stage in the first named room with a free cell to step onto."""
    if PRESENT.has(state.entities[agent_id]):
        return SUCCEEDED
    room = next((room_id for room_id in room_ids(state, intent.room) if state.room(room_id).entry(but=agent_id) is not None), None)
    return PRECONDITION_FAILED if room is None else IntentStep(Action("arrive", target=room), terminal=True)


def leave(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Go off stage, from the named room when one is given."""
    if not PRESENT.has(state.entities[agent_id]):
        return SUCCEEDED
    if intent.room is None:
        return IntentStep(Action("leave"), terminal=True)
    rooms = room_ids(state, intent.room)
    if not rooms:
        return PRECONDITION_FAILED
    if rooms[0] in state.space.rooms_at(state.space.pose(agent_id).location):
        return IntentStep(Action("leave"), terminal=True)
    return approach(state, nav, agent_id, rooms[0])


def pickup(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Take an item, first putting down what fills the hands."""
    agent = state.agent(agent_id)
    held = agent.held
    if kind(state.entities.get(intent.target)) != ITEM:
        return PRECONDITION_FAILED
    if intent.target in held:
        return SUCCEEDED
    if agent.hands_full:
        part = stow_part(state, agent_id)
        if part is not None:
            return _preparatory(_place_on(state, nav, agent_id, held[0], part))
    return approach_then(state, nav, agent_id, intent.target, Action("pickup", target=intent.target))


def place(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Put a held item on the target; with no target, on the floor in front."""
    held = state.agent(agent_id).held
    target = intent.target
    carried = intent.item if intent.item is not None else _held_for(state, held, target)
    if carried not in held:
        return SUCCEEDED if carried in state.entities and _placed_at(state, carried, target) else PRECONDITION_FAILED
    if target is None:
        return IntentStep(Action("place", target=carried), terminal=True)
    if isinstance(target, tuple):
        return IntentStep(Action("place", target=carried, position=target), terminal=True)
    return _place_on(state, nav, agent_id, carried, target)


def _place_on(state: HouseWorld, nav: Navigator, agent_id: int, carried: int, target_id: int) -> Step:
    """Open the target if it is shut, walk up to it, and place the carried item on it."""
    node = state.entities.get(target_id)
    if node is None:
        return PRECONDITION_FAILED
    # A shut asset still offers its open parts, so only an item or a part is opened first.
    door = state.object(target_id).lid
    if kind(node) != ASSET and door is not None and state.object(door.id).closed:
        return _preparatory(approach_then(state, nav, agent_id, target_id, Action("open", target=door.id)))
    return approach_then(state, nav, agent_id, target_id, Action("place", target=carried, position=target_id))


def _held_for(state: HouseWorld, held: list[int], target) -> int | None:
    """Which held item an unnamed `place` means: the one the target will take, else the first."""
    if len(held) < 2 or not isinstance(target, int):
        return next(iter(held), None)
    parts = (target, *state.children.get(target, ()))
    for item_id in held:
        item_type = state.entities[item_id].name
        if any(state.part(part_id).accepts(item_type) for part_id in parts):
            return item_id
    return held[0]


def _placed_at(state: HouseWorld, item_id: int, target) -> bool:
    if not isinstance(target, int):
        cell = state.object(item_id).floor_cell
        return cell is not None and target in (None, cell)
    holder = state.object(item_id).holder
    floor_room = state.object(item_id).room if state.object(item_id).floor_cell is not None else None
    return target in (state.parent(item_id), holder.id if holder else None, floor_room)


def cut(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    item = state.entities.get(intent.target)
    if kind(item) != ITEM:
        return PRECONDITION_FAILED
    if HALF.has(item):
        return SUCCEEDED
    return approach_then(state, nav, agent_id, item.id, Action("cut", target=item.id))


def inspect(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Walk up to an item and read its label; inspection opens no containers."""
    if kind(state.entities.get(intent.target)) != ITEM or state.object(intent.target).gates:
        return PRECONDITION_FAILED
    return approach_then(state, nav, agent_id, intent.target, Action("inspect", target=intent.target))


def vacuum(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Carry a running vacuum cleaner into the room, then work its floor."""
    if intent.target not in state.space.rooms() or not running_vacuum(state, agent_id):
        return PRECONDITION_FAILED
    if intent.target in state.space.rooms_at(state.space.pose(agent_id).location):
        return IntentStep(Action("vacuum", target=intent.target), terminal=True)
    return approach(state, nav, agent_id, intent.target)


def rub(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Scrub a washable item that needs it, or wash a face: one's own or a faced agent's."""
    target = agent_id if intent.target is None else intent.target
    node = state.entities.get(target)
    final = Action("rub", target=target)
    if kind(node) == ITEM:
        if not WASHABLE.has(node):
            return PRECONDITION_FAILED
        return approach_then(state, nav, agent_id, node.id, final) if needs_washing(node) else SUCCEEDED
    if kind(node) != AGENT or not PRESENT.has(node):
        return PRECONDITION_FAILED
    if node.id == agent_id or state.agent(agent_id).can_reach(node.id):
        return IntentStep(final, terminal=True)
    return approach(state, nav, agent_id, node.id)


def use(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    if intent.target not in state.entities:
        return PRECONDITION_FAILED
    final = Action("use", target=intent.target)
    if intent.target in state.agent(agent_id).held:
        return IntentStep(final, terminal=True)
    return approach_then(state, nav, agent_id, intent.target, final)


def occupy(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Take a free station of the target asset, or the target station part itself."""
    agent = state.entities[agent_id]
    target = state.entities.get(intent.target)
    occupied = state.entities.get(OCCUPIES.of(agent))
    if occupied is not None:
        return SUCCEEDED if intent.target in (occupied.id, state.parent(occupied.id)) else PRECONDITION_FAILED
    if target is None or not PRESENT.has(agent):
        return PRECONDITION_FAILED
    parts = [target] if kind(target) == PART else state.kids(target.id, PART)
    stations = (s for s in parts if STATION.has(s) and free_station_cell(state, s.id, agent_id) is not None)
    station = next(stations, None)
    if station is None:
        return PRECONDITION_FAILED
    return approach_then(state, nav, agent_id, state.parent(station.id), Action("occupy", target=station.id))


def vacate(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    if not OCCUPIES.has(state.entities[agent_id]):
        return SUCCEEDED
    return IntentStep(Action("vacate"), terminal=True)


def say(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Say the text aloud; with a receiver, walk until sharing a room with them first."""
    if not intent.text:
        return PRECONDITION_FAILED
    final = Action("say", text=intent.text, target=intent.receiver)
    if intent.receiver is None:
        return IntentStep(final, terminal=True)
    receiver = state.entities.get(intent.receiver)
    if kind(receiver) != AGENT or not PRESENT.has(receiver):
        return PRECONDITION_FAILED
    there = state.space.pose(receiver.id).location
    if PRESENT.has(state.entities[agent_id]) and state.space.rooms_at(state.space.pose(agent_id).location) & state.space.rooms_at(there):
        return IntentStep(final, terminal=True)
    # Speech needs a shared room, which a facing stance across a doorway does not give.
    return approach(state, nav, agent_id, state.space.room(there) or receiver.id)


def give(state: HouseWorld, nav: Navigator, intent: Intent, agent_id: int) -> Step:
    """Walk up to the receiver and hand over a held item."""
    agent = state.agent(agent_id)
    item, receiver = state.entities.get(intent.target), state.entities.get(intent.receiver)
    if kind(item) != ITEM or kind(receiver) != AGENT:
        return PRECONDITION_FAILED
    if state.parent(item.id) != agent.hands:
        return SUCCEEDED if state.parent(item.id) == state.agent(receiver.id).hands else PRECONDITION_FAILED
    if not PRESENT.has(receiver):
        return PRECONDITION_FAILED
    if state.space.pose(receiver.id).location in agent.front_cells:
        return IntentStep(Action("give", target=item.id, position=receiver.id), terminal=True)
    return approach(state, nav, agent_id, receiver.id)


VERBS: dict[str, Verb] = {
    "go_to": go_to,
    "arrive": arrive,
    "leave": leave,
    "pickup": pickup,
    "place": place,
    "give": give,
    "open": open_close(True),
    "close": open_close(False),
    "turn_on": switch(True),
    "turn_off": switch(False),
    "cut": cut,
    "inspect": inspect,
    "pour": reach_and("pour"),
    "fill": reach_and("fill"),
    "eat": consume("eat"),
    "drink": consume("drink"),
    "rub": rub,
    "use": use,
    "vacuum": vacuum,
    "occupy": occupy,
    "vacate": vacate,
    "say": say,
}
