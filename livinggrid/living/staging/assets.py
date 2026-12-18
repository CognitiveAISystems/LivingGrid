"""Assets props ask for, bound to the ones the scene has."""

from __future__ import annotations

from livinggrid.generation import SceneGenerationError
from livinggrid.household.catalog import Catalog
from livinggrid.household.model.graph import ASSET, PART
from livinggrid.household.model.house import HouseWorld

from ..scenario import Prop, matches


class Assets:
    """Find the scene's assets a declaration asks for; the layout made them all, so none is made here."""

    def __init__(self, state: HouseWorld, catalog: Catalog) -> None:
        self._state = state
        self._catalog = catalog

    def type_matches(self, declared: str, actual: str) -> bool:
        """Whether a scene asset answers a declared prop type.

        A declared type carrying a modifier (``filing_cabinet``) matches exactly:
        the modifier is the whole point of asking for it, and a plain ``cabinet``
        elsewhere in the scene does not carry its drawers. A plain declared type
        (``countertop``) still matches its variants (``utensils_countertop``).
        """
        base, modifiers = self._catalog.split_asset(declared)
        if modifiers:
            return actual == declared
        return self._catalog.split_asset(actual)[0] == base

    def types_in(self, asset_types: tuple[str, ...]) -> tuple[str, ...]:
        """The asset types of the scene that answer any of the declared ones."""
        return tuple(sorted({asset.name for asset in self._state.of(ASSET) if any(self.type_matches(t, asset.name) for t in asset_types)}))

    def bind(self, decl: Prop) -> list[int]:
        """Bind existing assets to a declaration, optionally requiring a part that takes an item type.

        An ``always_spawn`` asset was laid out for the scenario at generation; it is
        bound unowned and then claimed for ``owner``. Reading the scene is all it
        does until it binds, so trying a declaration costs only the scan.
        """
        if self._catalog.split_asset(decl.type)[0] not in self._catalog.assets:
            raise ValueError(f"assets: unknown catalog asset type {decl.type!r}")
        spawned = decl.spawn_policy == "always_spawn"
        part_item = self._catalog.split_item(decl.part_item_type)[0] if decl.part_item_type is not None else None
        found: list[int] = []
        for asset in self._state.of(ASSET):
            owners = self._state.object(asset.id).owners
            room_id = self._state.object(asset.id).room
            if (
                asset.id in decl.exclude_asset_ids
                or not self.type_matches(decl.type, asset.name)
                or not matches(self._state, asset, decl.properties, decl.states, decl.lacks)
                or (spawned and owners)
                or (not spawned and decl.owner and decl.owner not in owners)
                or (decl.rooms and (room_id is None or not self._state.room(room_id).names & set(decl.rooms)))
                or (part_item is not None and not any(part_item in self._state.part(part.id).spec.items for part in self._state.kids(asset.id, PART)))
            ):
                continue
            found.append(asset.id)
            if len(found) == decl.count:
                if spawned and decl.owner:
                    for asset_id in found:
                        self._state.object(asset_id).claim(decl.owner)
                return found
        raise SceneGenerationError(
            f"assets: could not bind {decl.count} existing {decl.type!r} asset(s) "
            f"(got {len(found)}; rooms={decl.rooms}, owner={decl.owner!r}, "
            f"part_item_type={decl.part_item_type!r}). "
            "A required asset must be declared in the scene/room configuration."
        )
