"""Preparing and eating food by hand: cutting, slicing, peeling, cracking, seasoning, serving."""

from __future__ import annotations

from math import ceil

from .transition import ActionTransition
from ..model.agents import Action
from ..model.house import HouseWorld
from .liquids import LOOSE
from ..model.graph import ITEM, PART, kind
from livinggrid.core.world import Entity
from ..model.keys import Property, State


CUTTABLE = Property("cuttable")
CUT_TOOL = Property("cut-tool")
PEELABLE = Property("peelable")
SEASONABLE = Property("seasonable")
SLICEABLE = Property("sliceable")
FOOD = Property("food")
CRACKED = State("cracked")
PEELED = State("peeled")
SLICED = State("sliced")
SPRINKLED = State("sprinkled")
HALF = State("half")
EDIBLE = State("edible")

# Has a shell that must come off before it cooks.
CRACKABLE = Property("crackable")
# Helpings left in a cooked mass.
PORTIONS = State("portions")

SEASONING = Property("seasoning")
BURNED = State("burned")

# What a share of a heap means; the hand knows fractions, not counts.
SHARES = {"all": 1.0, "half": 0.5, "third": 1 / 3, "quarter": 0.25}


class Eat(ActionTransition):
    """Consume a reachable item that is edible and not burned."""

    name = "eating"
    verb = "eat"
    duration = 90

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        item = state.entities[action.target]
        return kind(item) == ITEM and EDIBLE.has(item) and not BURNED.has(item)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        state.remove(action.target)


def _split(state: HouseWorld, item: Entity, pieces: int, predicates: dict) -> None:
    """Replace an item by this many pieces lying where it lay."""
    where = state.object(item.id).floor_cell or state.parent(item.id)
    state.remove(item.id)
    for _ in range(pieces):
        state.move(state.add(ITEM, name=item.name, predicates=dict(predicates)).id, where)


class Cut(ActionTransition):
    """Halve a reachable `cuttable` item with a held `cut-tool`; a half is not cut again."""

    name = "cutting"
    verb = "cut"
    duration = 30

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        tool = state.agent(agent_id).hand_item
        whole = CUTTABLE.has(target) and not HALF.has(target)
        return whole and tool is not None and CUT_TOOL.has(tool)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        target = state.entities[action.target]
        _split(state, target, 2, target.predicates | {HALF: True})


class Slice(ActionTransition):
    """Portion a `sliceable:<n>` item into its n slices in one stroke of a held `cut-tool`."""

    name = "slicing"
    verb = "slice"
    duration = 40

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        unsliced = _slices(target) >= 2 and not SLICED.has(target)
        return unsliced and state.agent(agent_id).held_with(CUT_TOOL) is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        target = state.entities[action.target]
        _split(state, target, _slices(target), target.predicates | {SLICED: True})


def _slices(item) -> int:
    """How many slices an item is portioned into, or zero if it is not sliced at all."""
    count = SLICEABLE.of(item)
    return count if type(count) is int else 0


class Peel(ActionTransition):
    """Strip a `peelable` item where it lies with a held `peel-tool`; no peelings are left."""

    name = "peeling"
    verb = "peel"
    duration = 20

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        target = state.entities[action.target]
        unpeeled = PEELABLE.has(target) and not PEELED.has(target)
        return unpeeled and state.agent(agent_id).held_with("peel-tool") is not None

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        PEELED.set(state.entities[action.target])


class Crack(ActionTransition):
    """Break a held shell open onto a part: the contents land there, the shell stays in hand."""

    name = "cracking"
    verb = "crack"
    duration = 10

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        held = self._whole(state, agent_id)
        return held is not None and state.part(action.target).accepts(held.name)

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        held = self._whole(state, agent_id)
        state.remove(held.id)
        contents = state.add_item(held.name, action.target)
        contents.predicates.update(held.predicates)
        CRACKED.set(contents)
        state.add_item("egg-shell", state.agent(agent_id).hands)

    @staticmethod
    def _whole(state: HouseWorld, agent_id: int) -> Entity | None:
        """The crackable object in hand, if it is still whole."""
        held = state.agent(agent_id).held_with(CRACKABLE)
        return None if held is None or CRACKED.has(held) else held


def sprinkled_with(item: Entity, substance: str) -> bool:
    """Whether this substance has been sprinkled over an item."""
    return SPRINKLED.of(item) == substance


class Sprinkle(ActionTransition):
    """Season everything `seasonable` on a part at once from a held `seasoning:<substance>`."""

    name = "sprinkling"
    verb = "sprinkle"
    duration = 10

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return bool(self._unseasoned(state, agent_id, action))

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        substance = SEASONING.of(state.agent(agent_id).held_with(SEASONING))
        for item in self._unseasoned(state, agent_id, action):
            SPRINKLED.set(item, substance)

    @staticmethod
    def _unseasoned(state: HouseWorld, agent_id: int, action: Action) -> list[Entity]:
        """Items on the target part the held seasoning has not reached yet."""
        shaker = state.agent(agent_id).held_with(SEASONING)
        if shaker is None or kind(state.entities[action.target]) != PART:
            return []
        substance = SEASONING.of(shaker)
        on_part = state.kids(action.target, ITEM)
        return [item for item in on_part if SEASONABLE.has(item) and not sprinkled_with(item, substance)]


class Scoop(ActionTransition):
    """Serve one helping off a cooked mass with a held `scoop-tool` onto a part that takes it.

    The mass carries a `portions` count; the helping carries none, so nobody serves from a plate.
    """

    name = "scooping"
    verb = "scoop"
    duration = 15

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        agent = state.agent(agent_id)
        mass = state.entities[action.target]
        destination = agent.destination_part(action.position)
        portions = PORTIONS.of(mass)
        if not LOOSE.has(mass) or not isinstance(portions, int) or portions < 1:
            return False
        if destination is None or agent.held_with("scoop-tool") is None:
            return False
        return mass.name in state.part(destination.id).spec.items

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        mass = state.entities[action.target]
        destination = state.agent(agent_id).destination_part(action.position)
        served = {key: value for key, value in mass.predicates.items() if key != PORTIONS}
        state.add(ITEM, destination.id, name=mass.name, predicates=served)
        remaining = PORTIONS.of(mass) - 1
        PORTIONS.set(mass, remaining)
        if remaining == 0:
            state.remove(mass.id)


class Sweep(ActionTransition):
    """Move a share of the pieces on one part onto another that takes them.

    `item_type` narrows the stroke to one type; the share is measured against the source.
    """

    name = "sweeping"
    verb = "sweep"
    duration = 15

    def applies(self, state: HouseWorld, agent_id: int, action: Action) -> bool:
        return bool(self._movable(state, agent_id, action))

    def effect(self, state: HouseWorld, agent_id: int, action: Action) -> None:
        destination = state.agent(agent_id).destination_part(action.position)
        for item in self._movable(state, agent_id, action):
            state.move(item.id, destination.id)

    @staticmethod
    def _movable(state: HouseWorld, agent_id: int, action: Action) -> list[Entity]:
        """The share of the source part the destination would take, in order."""
        source = state.entities[action.target]
        destination = state.agent(agent_id).destination_part(action.position)
        if kind(source) != PART or destination is None or destination is source:
            return []
        takes = state.part(destination.id).spec.items
        pieces = [
            item
            for item in state.kids(source.id, ITEM)
            if item.name in takes
            and action.item_type in (None, item.name)
            and not LOOSE.has(item)
        ]
        fraction = SHARES.get(action.share or "all", 1.0)
        # Round up, so a share of a single wedge still moves it.
        return pieces[: ceil(len(pieces) * fraction)]
