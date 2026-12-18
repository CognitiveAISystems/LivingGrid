"""Questions scenarios ask of the world: who holds what, what stands where, what is left to do."""

from __future__ import annotations

from collections.abc import Iterable

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import ARM, PRESENT, offsets
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.keys import Property
from livinggrid.household.transitions.food import BURNED, EDIBLE, FOOD
from livinggrid.household.transitions.heat import COOKED_STATES, COOKING
from livinggrid.household.model.agents import STATION
from livinggrid.household.transitions.switches import POWERED

from .intents import Intent
from .intents.navigation import nearest_to_face
from .persona import PERSON
from .scenario import Prop

LINER = Property("liner")
# Where a helping ends up once served, and so what no longer counts as food waiting for a plate.
DISHES = ("plate", "bowl")
# What a meal is cooked in rather than eaten off; washed by hand at the sink.
COOKWARE = ("pan", "pot")
DINING_ROOMS = ("kitchen", "dining-room")
KITCHEN_ROOMS = ("kitchen",)
# Where the dishwasher and the crockery cupboard stand, in a home or an office.
WASHING_UP_ROOMS = ("kitchen", "office-kitchen")
# Where used crockery is put down, and therefore collected from.
CROCKERY_ROOMS = ("kitchen", "dining-room", "office-kitchen")
DINING_SURFACE = Property("dining-surface")
# The table a household eats at. A plain `table` also answers for its variants, so the
# declaration asks for a part a plate can be laid on, which a side table lacks.
DINING_TABLE_PROP = Prop(
    key="table",
    kind="asset",
    type="table",
    rooms=DINING_ROOMS,
    policy="require",
    part_item_type="plate",
)


def residents_at_home(state: HouseWorld) -> list[int]:
    """Every person present: the people a meal has to feed."""
    return sorted(person.id for person in state.of(AGENT) if PERSON.has(person) and PRESENT.has(person))


def step_aside(state: HouseWorld, agent_id: int) -> Intent | None:
    """Send a body that is done working to the open middle of the room it stands in.

    Asset lines the walls, so the cells a body uses it from are the ones others walk through.
    """
    if not PRESENT.has(state.entities[agent_id]):
        return None
    here = state.space.pose(agent_id).location
    room_id = state.space.room(here)
    if room_id is None:
        return None
    floor = state.space.locations(room_id)
    taken = state.outdoors.standing(but=agent_id)
    house = state.house
    centre = ((min(x for x, _ in floor) + max(x for x, _ in floor)) // 2, (min(y for _, y in floor) + max(y for _, y in floor)) // 2)
    distance = state.space.distance_to({centre})
    free = [cell for cell in sorted(floor, key=lambda cell: (distance(cell), cell)) if cell not in taken and house.walkable(cell)]
    if not free:
        return None
    # The nearest open cell, so the spot is somewhere two bodies can pass.
    spot = next((cell for cell in free if all(house.walkable(side) for side in state.space.around(cell))), free[0])
    return None if spot == here else Intent("go_to", spot)


def holding(state: HouseWorld, prop: str, agent_id: int) -> Entity | None:
    """The held item if it carries a property."""
    item = state.agent(agent_id).hand_item
    return item if item is not None and prop in item.predicates else None


def nearest(state: HouseWorld, ids: Iterable[int], agent_id: int) -> int | None:
    """The nearest id with a route to it, or the first candidate when all are blocked for now."""
    candidates = sorted(ids)
    best = nearest_to_face(state, agent_id, candidates)
    return best if best is not None else next(iter(candidates), None)


def item_at_asset(state: HouseWorld, item_id: int, asset_id: int | None) -> bool:
    """Whether an item lies on a part of this asset; any asset when none is named."""
    holder = state.object(item_id).holder if item_id in state.entities else None
    return asset_id is None or (holder is not None and holder.id == asset_id)


def item_inside(state: HouseWorld, item_id: int, container_id: int) -> bool:
    """Whether an item is anywhere inside a container, however deep."""
    node = state.entities.get(item_id)
    while node is not None and state.parent(node.id) is not None:
        if state.parent(node.id) == container_id:
            return True
        node = state.entities.get(state.parent(node.id))
    return False


def standing_on(state: HouseWorld, item_id: int) -> int | None:
    """The asset whatever holds this item eventually rests on."""
    root = state.object(item_id).root if item_id in state.entities else None
    return root.id if kind(root) == ASSET and root.id != item_id else None


def room_type(state: HouseWorld, item_id: int) -> str | None:
    """The type of the room a thing is in, whether it stands or is carried."""
    room = state.entities.get(state.space.room(state.object(item_id).cell))
    return room.name if room is not None else None


def part_of_type(state: HouseWorld, owner_id: int, part_type: str) -> int | None:
    """The owner's part of a type."""
    return next((part.id for part in state.kids(owner_id, PART) if part.name == part_type), None)


def open_step(state: HouseWorld, part_id: int | None) -> Intent | None:
    """Open whatever still stands between an agent and a part, outermost first."""
    part = state.entities.get(part_id)
    if kind(part) != PART:
        return None
    door = state.part(part_id).behind
    if door is not None and state.object(door.id).closed:
        return Intent("open", state.parent(door.id))
    return Intent("open", part_id) if state.object(part.id).closed else None


def _stations(state: HouseWorld, asset_id: int, posture: str) -> list[Entity]:
    return [part for part in state.kids(asset_id, PART) if STATION.of(part) == posture]


def nearest_stations(state: HouseWorld, asset_id: int, count: int = 1, posture: str = "seated") -> list[int]:
    """Asset in the anchor's room that a body can take up in a posture, closest first."""
    room = state.object(asset_id).room
    if room is None:
        return []

    def gap(candidate_id: int) -> int:
        """Chebyshev distance between the two footprints."""
        footprint, other = state.space.locations(asset_id), state.space.locations(candidate_id)
        return min(max(abs(ax - cx), abs(ay - cy)) for ax, ay in footprint for cx, cy in other)

    candidates = [asset.id for asset in state.of(ASSET) if state.object(asset.id).room == room and asset.id != asset_id and _stations(state, asset.id, posture)]
    return sorted(candidates, key=lambda candidate_id: (gap(candidate_id), candidate_id))[:count]


def nearest_reaching_stations(state: HouseWorld, target_id: int, count: int = 1, posture: str = "seated", asset_type: str | None = None) -> list[int]:
    """Nearby stations from every cell of which a body can reach the target.

    A chair elsewhere in the room would make an actor alternate between sitting and walking back.
    """
    target_cells = state.object(target_id).cells

    def reaches(asset_id: int) -> bool:
        cells = {cell for part in _stations(state, asset_id, posture) for cell in state.object(part.id).cells}
        return all(any(target_cells.intersection(state.outdoors.zone(pose, offsets(ARM))) for pose in state.space.poses(cell)) for cell in cells)

    candidates = nearest_stations(state, target_id, count=len(state.of(ASSET)), posture=posture) if target_cells else []
    usable = [asset_id for asset_id in candidates if asset_type in (None, state.entities[asset_id].name) and reaches(asset_id)]
    return usable[:count]


def bin_liner(state: HouseWorld, bin_id: int) -> int | None:
    """The bag this bin is lined with."""
    return next((item.id for item in state.object(bin_id).contents if item.name == "trash-bag"), None)


def waste_part(state: HouseWorld, bin_id: int) -> int | None:
    """Where rubbish thrown into this bin lands: inside its liner, else in the bin itself."""
    for owner_id in (bin_liner(state, bin_id), bin_id):
        parts = state.object(owner_id).supports if owner_id else []
        if parts:
            return parts[0].id
    return None


def eatable(state: HouseWorld, item_id: int) -> bool:
    """Whether eating would accept this thing: edible and not burned."""
    item = state.entities.get(item_id)
    return kind(item) == ITEM and EDIBLE.has(item) and not BURNED.has(item)


def at_home(state: HouseWorld, item_ids: list[int]) -> list[int]:
    """Of these, the ones on assets inside a room: household stock rather than shop stock."""
    return [item_id for item_id in item_ids if standing_on(state, item_id) and state.object(standing_on(state, item_id)).room is not None]


def holds_food(state: HouseWorld, item_id: int) -> bool:
    """Whether food is still sitting on this dish or in this pan."""
    return any(FOOD.has(item) for item in state.object(item_id).contents)


def over_heat(state: HouseWorld, item_id: int) -> bool:
    """Whether this is still on an appliance that is switched on."""
    appliance = state.entities.get(standing_on(state, item_id))
    return appliance is not None and POWERED.has(appliance)


def still_cooking(state: HouseWorld) -> list[int]:
    """Ingredients on the heat that can still be cooked the way they are."""
    return sorted(
        item.id
        for item in state.of(ITEM)
        if any(able.has(item) and not done.has(item) for able, done in COOKING) and not BURNED.has(item) and over_heat(state, item.id)
    )


def waiting_food(state: HouseWorld, types: tuple[str, ...] = ()) -> list[int]:
    """Cooked food nobody has served yet: off the heat, not on a dish, the dining table or in the rubbish.

    `types` narrows the question to one cook's dishes.
    """
    found: list[int] = []
    for item in state.of(ITEM):
        cooked = any(key.has(item) for key in COOKED_STATES) and eatable(state, item.id)
        part = state.entities.get(state.parent(item.id))
        if not cooked or (types and item.name not in types) or kind(part) != PART:
            continue
        holder = state.entities.get(state.parent(part.id))
        binned = kind(holder) == ITEM and (holder.name == "trash-bag" or LINER.has(holder))
        asset = state.entities.get(standing_on(state, item.id))
        in_ashcan = asset is not None and asset.name == "ashcan"
        served = DINING_SURFACE.has(part) or (kind(holder) == ITEM and holder.name in DISHES)
        if not (binned or in_ashcan or served or over_heat(state, item.id)):
            found.append(item.id)
    return sorted(found)
