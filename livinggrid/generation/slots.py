"""Rule-based item placement on compatible parts."""

from __future__ import annotations

import random
from collections.abc import Callable, Collection
from dataclasses import dataclass, field

from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.graph import ASSET, ITEM, PART
from livinggrid.core.world import Entity


@dataclass
class PartSlot:
    """One placed part and the item types it may hold."""

    part_id: int
    part_type: str
    asset_id: int
    asset_type: str
    # Every name a declaration may use for the room this part stands in:
    # instance id, base type, and the variant-qualified forms.
    room_names: frozenset[str]
    allowed: frozenset[str]
    # What lies here is put away inside the asset: a drawer, a basin.
    inside: bool
    # How many loose objects belong here before anybody touches the scene. Not a
    # ceiling: nothing stops a routine piling a worktop high afterwards.
    clutter: int
    used: int = 0

    @property
    def remaining(self) -> int:
        return self.clutter - self.used

    @property
    def weight(self) -> int:
        return self.remaining


# Spawns an item under a part, given the part id and extra properties.
ItemBuilder = Callable[[str, "list[str] | None"], Entity]


@dataclass
class PlacementRules:
    """Allow-list index over placed parts + a builder that keeps to it."""

    slots: list[PartSlot] = field(default_factory=list)

    @classmethod
    def from_state(cls, state: HouseWorld) -> PlacementRules:
        """Index every asset part that names what it may hold."""
        slots: list[PartSlot] = []
        for asset in state.of(ASSET):
            room_id = state.object(asset.id).room
            names = frozenset(state.room(room_id).names) if room_id is not None else frozenset()
            for part in state.kids(asset.id, PART):
                spec = state.part(part.id).spec
                if not spec.items:
                    continue
                clutter = state.catalog.parts[part.name].clutter if spec.clutter is None else spec.clutter
                slots.append(
                    PartSlot(
                        part_id=part.id,
                        part_type=part.name,
                        asset_id=asset.id,
                        asset_type=asset.name,
                        room_names=names,
                        allowed=frozenset(spec.items),
                        inside=state.part(part.id).inside,
                        clutter=clutter,
                        used=len(state.kids(part.id, ITEM)),
                    )
                )
        return cls(slots)

    def eligible_slots(
        self,
        item_type: str,
        *,
        room_type: str | None = None,
        asset_types: tuple[str, ...] | None = None,
        part_types: tuple[str, ...] | None = None,
        inside: bool | None = None,
        exclude_asset_id: int | None = None,
        exclude_asset_ids: Collection[str] = (),
        bounded: bool = True,
        catalog_only: bool = True,
    ) -> list[PartSlot]:
        excluded = set(exclude_asset_ids)
        if exclude_asset_id is not None:
            excluded.add(exclude_asset_id)
        result: list[PartSlot] = []
        for slot in self.slots:
            if catalog_only and item_type not in slot.allowed:
                continue
            # Background clutter is budgeted; scenario props are not. What an
            # episode needs on the table has nothing to do with how bare a
            # table normally looks.
            if bounded and slot.remaining <= 0:
                continue
            # A room reference names one instance, a whole type, or a variant.
            if room_type is not None and room_type not in slot.room_names:
                continue
            if asset_types is not None and slot.asset_type not in asset_types:
                continue
            if part_types is not None and slot.part_type not in part_types:
                continue
            if inside is not None and inside != slot.inside:
                continue
            if slot.asset_id in excluded:
                continue
            result.append(slot)
        return result

    def place(
        self,
        state: HouseWorld,
        item_type: str,
        rng: random.Random,
        *,
        build: ItemBuilder,
        room_type: str | None = None,
        asset_types: tuple[str, ...] | None = None,
        part_types: tuple[str, ...] | None = None,
        inside: bool | None = None,
        owner_name: str | None = None,
        exclude_asset_id: int | None = None,
        exclude_asset_ids: Collection[str] = (),
        bounded: bool = True,
        catalog_only: bool = True,
    ) -> Entity | None:
        """Place an item on a compatible part when possible."""

        slots = self.eligible_slots(
            item_type,
            room_type=room_type,
            asset_types=asset_types,
            part_types=part_types,
            inside=inside,
            exclude_asset_id=exclude_asset_id,
            exclude_asset_ids=exclude_asset_ids,
            bounded=bounded,
            catalog_only=catalog_only,
        )
        if not slots:
            return None

        # Persona/scenario-owned items should start on their owner's compatible
        # assets when one has room.  Falling back to any compatible slot is
        # still necessary for owned consumables whose intended station (for
        # example a kitchen table) is shared rather than personally owned.
        if owner_name:
            preferred = [
                slot
                for slot in slots
                if owner_name in state.object(slot.asset_id).owners
            ]
            if preferred:
                slots = preferred

        weights = [slot.weight for slot in slots] if bounded else None
        slot = rng.choices(slots, weights=weights, k=1)[0]

        item = build(slot.part_id, None)
        if owner_name:
            state.object(item.id).claim(owner_name)
        # What is not budgeted does not spend the budget either: a stack of
        # plates in the cupboard is storage, and charging it would leave the
        # tea and the sugar in that kitchen with nowhere to go.
        if bounded:
            slot.used += 1
        return item

