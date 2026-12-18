"""Populate only explicit baseline inventory, never part allow-lists."""

from __future__ import annotations

import logging
import random
from collections import Counter
from dataclasses import dataclass, field

from livinggrid.household.catalog import SceneConfig, DemandSpec, split_room_prefix
from livinggrid.household.model.house import HouseWorld
from .slots import PlacementRules
from livinggrid.core.world import Entity
from livinggrid.household.model.graph import PART

log = logging.getLogger(__name__)


@dataclass
class Demand:
    """One unit of baseline demand: an item, where it belongs, what is in it.

    Two names, because they answer different questions. ``build_type`` is the
    compound name the catalog resolves — ``water_box`` picks the variant whose
    inside holds packs of bottles. ``item_type`` is the base type an allow-list
    is written in terms of, since a `water_box` is, to every part that might
    take it, a box.
    """

    build_type: str
    item_type: str
    room_type: str | None
    assets: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    # A set the household owns is not clutter to be budgeted: six plates a head
    # go in the cupboard as a stack, however bare a shelf normally looks.
    budgeted: bool = True
    contains: list[Demand] = field(default_factory=list)


def populate_parts(state: HouseWorld, config: SceneConfig, rng: random.Random) -> None:
    """Place the baseline inventory declared for the scene's domain.

    A part's catalog ``items`` is an allow-list of plausible item types, not a request
    to instantiate every listed type.  Quantities come solely from
    ``inventory.per_household`` / ``inventory.per_office``; personas and active
    scenarios add the rest later.
    """
    rules = PlacementRules.from_state(state)
    demand = _baseline_demand(config, rng)
    rng.shuffle(demand)
    # A declaration that names its assets, or brings something inside it, is
    # a deliberate composition rather than background: the fruit bowl gets the
    # tabletop before a loose apple can take the only place on it.
    demand.sort(key=lambda unit: not (unit.assets or unit.contains))

    for unit in demand:
        placed = rules.place(
            state,
            unit.item_type,
            rng,
            room_type=unit.room_type,
            asset_types=unit.assets or None,
            part_types=unit.parts or None,
            build=_builder(state, unit.build_type),
            bounded=unit.budgeted,
        )
        if placed is not None:
            _fill(state, config, placed, unit.contains)
            continue
        log.warning(
            "no part in room %r allows item %r; skipped",
            unit.room_type,
            unit.item_type,
        )


def _builder(state: HouseWorld, build_type: str):
    """What adds an item of one declaration, keyed by its compound catalog name."""

    def build(part_id: int, properties: list[str] | None) -> Entity:
        return state.add_item(build_type, part_id, properties=properties)

    return build


def _fill(state: HouseWorld, config: SceneConfig, holder: Entity, contents: list[Demand]) -> None:
    """Put the declared contents inside an item, and theirs inside them.

    Placement proper indexes asset parts only, so nothing random ever lands
    inside an item. Nesting happens here, and only where a declaration asked for it.
    """
    for unit in contents:
        parts = state.kids(holder.id, PART)
        part = next((part for part in parts if unit.item_type in state.part(part.id).spec.items), None)
        if part is None:
            log.warning("%r has no part that takes %r; skipped", holder.name, unit.item_type)
            continue
        item = _builder(state, unit.build_type)(part.id, None)
        _fill(state, config, item, unit.contains)


def _room_counts(config: SceneConfig) -> Counter[str]:
    """How many rooms answer to each name a declaration may use.

    Same vocabulary as `room_names` — instance id, base type, and each
    variant-qualified form — so ``master_bedroom`` addresses one room of the
    three a house calls ``bedroom``. Room types the scene does not instantiate
    are present at zero, which is what tells a declaration apart from an item
    property modifier that merely looks like a room.
    """
    answering: dict[str, set[str]] = {name: set() for name in config.room_types}
    for room_id, room in config.rooms.items():
        names = {room_id, room.room_type} | {f"{prop}_{room.room_type}" for prop in room.properties}
        for name in names:
            answering.setdefault(name, set()).add(room_id)
    return Counter({name: len(rooms) for name, rooms in answering.items()})


def _baseline_demand(config: SceneConfig, rng: random.Random) -> list[Demand]:
    """Expand the domain's inventory table into one entry per required item.

    A compound key such as ``kitchen_waffle_towel`` names the base item type
    (``towel``); modifiers naming a room — one instance or a whole type —
    constrain placement, and the remaining modifiers become item properties.
    """
    counts = _room_counts(config)
    demand: list[Demand] = []
    for key, spec in config.catalog.inventory.for_domain(config.scene.domain).items():
        demand.extend(_expand(config, key, spec, counts, rng))
    return demand


def _expand(
    config: SceneConfig,
    key: str,
    spec: DemandSpec,
    counts: Counter[str],
    rng: random.Random,
) -> list[Demand]:
    """One declaration into as many independent units as it asked for.

    A declaration is per room, not per dwelling: a house with three bedrooms
    furnishes three of them, so what a key asks for is drawn once per room that
    answers to the name it gives. Each draw samples afresh — three bedrooms are
    three bedrooms, not one bedroom copied out three times — and so does each
    copy's contents: two shopping bags are not obliged to hold the same object.
    A `per_resident` declaration is multiplied by the household on top of that.
    """
    item_type, modifiers = config.catalog.split_item(key)
    room, rest = split_room_prefix(modifiers, set(counts))
    # The room is placement's business; everything else is the item's own name.
    build_type = "_".join([*rest, item_type])
    units: list[Demand] = []
    per_head = len(config.personas) if spec.per_resident else 1
    for _ in range(counts[room] if room else 1):
        for _ in range(max(spec.sample(rng) * per_head, spec.floor)):
            contents: list[Demand] = []
            for inner_key, inner_spec in spec.contains.items():
                contents += _expand(config, inner_key, inner_spec, counts, rng)
            units.append(
                Demand(
                    build_type=build_type,
                    item_type=item_type,
                    room_type=room,
                    assets=tuple(spec.assets),
                    parts=tuple(spec.parts),
                    budgeted=not spec.per_resident,
                    contains=contents,
                )
            )
    return units

