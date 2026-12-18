"""Items props ask for: found in the scene or made for it, put away inside a container or laid on the floor, and where each came from."""

from __future__ import annotations

import random
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from itertools import product
from typing import Any

from livinggrid.core.world import Entity
from livinggrid.generation import PlacementRules, SceneGenerationError
from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.graph import ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld

from ..scenario import Prop, matches
from .assets import Assets


@dataclass(frozen=True)
class _ItemQuery:
    """Where a wanted item may sit and what it must look like."""

    base_type: str
    modifiers: tuple[str, ...]
    rooms: tuple[str, ...]
    asset_types: tuple[str, ...]
    part_types: tuple[str, ...]
    # Put away inside the asset, out on it, or either when None.
    inside: bool | None
    lacks: tuple[str, ...]
    states: Mapping[str, Any]
    exclude_assets: frozenset[int]

    def wants_asset(self, state: HouseWorld, asset: Entity) -> bool:
        if asset.id in self.exclude_assets:
            return False
        if self.asset_types and asset.name not in self.asset_types:
            return False
        if not self.rooms:
            return True
        room_id = state.object(asset.id).room
        return room_id is not None and bool(state.room(room_id).names & set(self.rooms))

    def wants_part(self, state: HouseWorld, part: Entity) -> bool:
        return self.inside in (None, state.part(part.id).inside) and (not self.part_types or part.name in self.part_types)

    def wants_item(self, state: HouseWorld, node: Entity) -> bool:
        # A variant is not interchangeable with its base: a pack of pork is no
        # use to somebody who asked for rice.
        return (
            kind(node) == ITEM
            and node.name == self.base_type
            and matches(state, node, self.modifiers, self.states, self.lacks)
        )


class Items:
    """Find or make the items declarations ask for, and record which scenario or persona each came from."""

    def __init__(self, state: HouseWorld, config: SceneConfig, rng: random.Random, origins: dict[int, str], assets: Assets) -> None:
        self._state = state
        self._config = config
        self._rng = rng
        self._assets = assets
        # The scenario or persona each staged thing came from, by id.
        self._origins = origins

    def ensure(self, decl: Prop) -> list[int]:
        """Provide the requested number of matching items.

        ``inside`` of ``None`` means either will do — the right request for a
        belonging that is as much at home in a drawer as on a shelf. ``exclude_asset_ids`` bars assets the item must not start
        at, such as the container a ``fits_in`` prop is only meant to fit later.
        """
        asset_types = self._assets.types_in(decl.assets)
        if decl.assets and not asset_types:
            raise SceneGenerationError(
                f"ensure: could not provide {decl.type!r} — the scene has no "
                f"assets of types {decl.assets}"
            )
        query = self._item_query(decl, decl.type, asset_types)
        ids: list[int] = []
        for _ in range(decl.count):
            item = self._ensure_one(decl, query, decl.exclude_item_ids | set(ids))
            if item is None:
                raise SceneGenerationError(
                    f"ensure: could not provide {decl.type!r} "
                    f"(got {len(ids)}/{decl.count}; rooms={decl.rooms}, "
                    f"assets={decl.assets}, policy={decl.spawn_policy!r})"
                )
            ids.append(item.id)
        return ids

    def stow(self, decl: Prop, container_ids: Iterable[int]) -> list[int]:
        """Spawn items inside an already-bound container prop.

        Layout placement indexes asset parts only, so an item that
        belongs inside another item — a meal in its takeaway box — has no slot
        it could ever be placed into and must be built against the container
        directly.
        """
        ids: list[int] = []
        # The allow-list is matched on the base type and the variant is what
        # gets built, the same split `_ensure_one` makes.
        base_type, _ = self._config.catalog.split_item(decl.type)
        for _ in range(decl.count):
            part_id = self._free_stow_part(container_ids, base_type)
            if part_id is None:
                raise SceneGenerationError(
                    f"stow: no bound container still takes {decl.type!r} "
                    f"(got {len(ids)}/{decl.count})"
                )
            item = self._spawn(decl, part_id, list(decl.properties))
            self._apply_claim_and_states(item, decl)
            ids.append(item.id)
        return ids

    def floor(self, decl: Prop, anchor_id: int) -> list[int]:
        """Lay declared floor hazards on free floor near an anchor.

        Floor placement is explicit initial state, never a way to bypass an
        item's asset allow-list, so `Prop` rejects placement fields here.
        """
        catalog = self._config.catalog
        choices = decl.types or (decl.type,)
        if any(catalog.split_item(t)[0] not in catalog.items for t in choices):
            raise ValueError("floor_near requires known catalog item types")
        properties = list(decl.properties)
        state = self._state
        origin = state.object(anchor_id).cell
        if origin is None:
            raise ValueError("floor_near anchor must have a concrete physical location")
        room = state.space.room(origin)
        if room is None:
            raise ValueError("floor_near anchor must belong to a room")
        occupied = state.outdoors.standing()
        candidates = sorted((c for c in state.space.locations(room)
            if abs(c[0]-origin[0])+abs(c[1]-origin[1]) <= 3
            and c not in occupied and state.space.standable(c)
            and not state.house.assets_at(c)),
            key=lambda c: (abs(c[0]-origin[0])+abs(c[1]-origin[1]), c))
        if not candidates:
            raise SceneGenerationError(f"floor_near {decl.floor_near!r} has no free floor landing")
        ids = []
        for _ in range(decl.count):
            item = self._spawn(decl, candidates[0], properties, self._rng.choice(choices))
            self._apply_claim_and_states(item, decl)
            ids.append(item.id)
        return ids

    def viable_types(self, choices: tuple[str, ...], decl: Prop) -> tuple[str, ...]:
        """Types with a free allow-listed slot, or an item already reusable."""
        asset_types = self._assets.types_in(decl.assets)
        if decl.assets and not asset_types:
            return ()
        rules = PlacementRules.from_state(self._state)
        viable: list[str] = []
        for item_type in choices:
            placeable = any(
                rules.eligible_slots(
                    item_type,
                    room_type=room_type,
                    asset_types=asset_types or None,
                    part_types=decl.part_types or None,
                    inside=decl.inside,
                    bounded=False,
                )
                for room_type in decl.rooms or (None,)
            )
            reusable = (
                decl.spawn_policy != "always_spawn"
                and self._find_existing(self._item_query(decl, item_type, asset_types), None, ())
                is not None
            )
            if placeable or reusable:
                viable.append(item_type)
        return tuple(viable)

    def ambiguous_assets(self, item_type: str) -> set[int]:
        """Asset where a second ``item_type`` could not be named apart.

        A request can say no more than the type, the asset it stands on and
        the room, so an object of this type already sitting on an asset of some
        type in some room exhausts that phrasing: another one placed there would
        answer to the same words.
        """
        state = self._state
        holders = (state.object(node.id).holder for node in state.of(ITEM) if node.name == item_type)
        taken = {
            (state.entities[state.object(holder.id).room].name if state.object(holder.id).room else None, holder.name)
            for holder in holders
            if kind(holder) == ASSET
        }
        excluded: set[int] = set()
        for asset in state.of(ASSET):
            room = state.entities.get(state.object(asset.id).room)
            if (None if room is None else room.name, asset.name) in taken:
                excluded.add(asset.id)
        return excluded

    def stowable(self, item_type: str, accepted: tuple[str, ...]) -> bool:
        """Whether a declared type may go where `accepted` types are allowed.

        A compound name passes wherever its base type does. Allow-lists are
        matched against `Item.name`, which carries the base — `chicken_meat`
        is meat, and the variety rides along as a property.
        """
        base, _ = self._config.catalog.split_item(item_type)
        return base in accepted

    def stowable_types(self, asset_ids: Iterable[int]) -> tuple[str, ...]:
        """Item types these assets will take inside."""
        accepted: set[str] = set()
        for asset_id in asset_ids:
            for part_id in self._state.children.get(asset_id, ()):
                if kind(self._state.entities[part_id]) == PART and self._state.part(part_id).inside:
                    accepted.update(self._state.part(part_id).spec.items)
        return tuple(sorted(accepted))

    def _free_stow_part(self, container_ids: Iterable[int], item_type: str) -> int | None:
        """The first inner part of these containers that takes this type.

        The allow-list matters as much as the free slot: a drawer with room for
        another folder is still not somewhere a fork belongs.
        """
        for container_id in container_ids:
            for part_id in self._state.children.get(container_id, ()):
                if self._state.part(part_id).accepts(item_type) and self._state.part(part_id).inside:
                    return part_id
        return None

    def _item_query(
        self, decl: Prop, item_type: str, asset_types: tuple[str, ...]
    ) -> _ItemQuery:
        # The compound name is what gets built — it resolves the catalog variant.
        # The base type is what gets matched — allow-lists and `Item.name` both
        # carry the base, and the modifiers ride along as properties.
        base_type, modifiers = self._config.catalog.split_item(item_type)
        return _ItemQuery(
            base_type=base_type,
            modifiers=tuple(modifiers),
            rooms=decl.rooms,
            asset_types=asset_types,
            part_types=decl.part_types,
            inside=decl.inside,
            lacks=decl.lacks,
            states=decl.states,
            exclude_assets=decl.exclude_asset_ids,
        )

    def _ensure_one(self, decl: Prop, query: _ItemQuery, skip_ids: set[int]) -> Entity | None:
        item = None
        if decl.spawn_policy != "always_spawn":
            item = self._find_existing(query, decl.owner, skip_ids)
        if item is None and decl.spawn_policy != "require":
            item = self._spawn_prop(decl, query)
        if item is not None:
            self._apply_claim_and_states(item, decl)
        return item

    def _find_existing(
        self, query: _ItemQuery, owner: str | None, skip_ids: Collection[int]
    ) -> Entity | None:
        """Return an existing item matching the query, preferring the owner's own.

        Declared states constrain the match as properties do. Without that a
        scenario wanting a clean plate takes the one another scenario has just
        dirtied and wipes it, and the second scenario never arms.
        """
        claimable: Entity | None = None
        for asset in self._state.of(ASSET):
            if not query.wants_asset(self._state, asset):
                continue
            for part in self._state.kids(asset.id, PART):
                if not query.wants_part(self._state, part):
                    continue
                for node in self._state.kids(part.id, ITEM):
                    if not query.wants_item(self._state, node) or node.id in skip_ids:
                        continue
                    if owner is None or owner in self._state.object(node.id).owners:
                        return node
                    if not self._state.object(node.id).owners:
                        claimable = claimable or node
        return claimable

    def _spawn_prop(self, decl: Prop, query: _ItemQuery) -> Entity | None:
        """Create an item matching the query."""
        state = self._state
        rules = PlacementRules.from_state(state)
        # The catalog's allow-lists and `inside` pick the spot when they can; where
        # they and the declaration disagree, the scenario's room and assets win.
        passes = ((True, query.inside), (False, query.inside), (False, None))
        for (catalog_only, put_away), room_type in product(passes, query.rooms or (None,)):
            spawned = rules.place(
                state,
                query.base_type,
                self._rng,
                build=lambda part_id, p: self._spawn(decl, part_id, p),
                room_type=room_type,
                asset_types=query.asset_types or None,
                part_types=query.part_types or None,
                inside=put_away,
                owner_name=decl.owner,
                exclude_asset_ids=query.exclude_assets,
                bounded=False,
                catalog_only=catalog_only,
            )
            if spawned is not None:
                return spawned
        return None

    def _spawn(self, decl: Prop, where: int | tuple, properties: list[str], item_type: str | None = None) -> Entity:
        """Build a declared item on a part or a floor cell, and record where it and its parts came from."""
        item = self._state.add_item(item_type or decl.type, where, properties)
        self._origins.update(dict.fromkeys(self._state.subtree(item.id), decl.origin))
        return item

    def _apply_claim_and_states(self, item: Entity, decl: Prop) -> None:
        for prop in decl.properties:
            if prop not in item.predicates:
                item.predicates[prop] = True
        if decl.owner:
            self._state.object(item.id).claim(decl.owner)
        self._state.update(item.id, decl.states | dict.fromkeys(decl.lacks))
