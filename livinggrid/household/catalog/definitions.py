"""The catalog: what types of parts, items and assets exist, how a compound name picks a variant, and what a house keeps in stock."""

from __future__ import annotations

import warnings
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator


def split_compound(name: str, known: set[str]) -> tuple[str, list[str]]:
    """A compound name's base type, the longest known tail, and the modifiers before it."""
    words = name.split("_")
    for start in range(len(words)):
        candidate = "_".join(words[start:])
        if candidate in known:
            return candidate, words[:start]
    return name, []


def reject_underscore(value: str, kind: str) -> None:
    """Require one semantic atom to use hyphens instead of underscores."""
    if "_" in value:
        raise ValueError(f"{kind} {value!r} must use hyphens; underscores separate compound-name modifiers")


def _facts(properties: Iterable[str], predicates: dict) -> dict:
    """Predicates from properties and given predicates: a property holds, `name:value` gives a predicate its value, a predicate of no value is left out."""
    facts = {}
    for prop in properties:
        key, _, value = prop.partition(":")
        facts[key] = (int(value) if value.isdigit() else value) if value else True
    return facts | {key: value for key, value in predicates.items() if value is not None}


class PartDef(BaseModel):
    """A type of part (catalog/parts.yaml): whether it opens, whether what lies on it is put away inside, and how many loose objects it normally carries."""

    model_config = ConfigDict(extra="forbid")

    openable: bool = False
    inside: bool = False
    clutter: int = Field(default=4, ge=0)


class PartSpec(BaseModel):
    """A part an item or asset is made of: its type, properties, and what may lie on it."""

    model_config = ConfigDict(extra="forbid")

    properties: list[str] = Field(default_factory=list)
    type: str
    behind_lid: bool = False
    items: list[str] = Field(default_factory=list)
    clutter: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_property_names(self) -> PartSpec:
        for name in self.properties:
            reject_underscore(name, "Part property")
        return self

    def starting(self, openable: bool) -> dict:
        """The part's predicates; a part of an openable type is openable."""
        return _facts([*self.properties, *(["openable"] if openable else [])], {})


class Variant(BaseModel):
    """Optional overrides for a named catalog variant."""

    model_config = ConfigDict(extra="forbid")

    # Asset-only sizing/placement overrides
    width: int | None = None
    height: int | None = None
    passable: bool | None = None
    tall: bool | None = None
    free_sides: int | None = None
    wall_side: str | None = None
    host_types: list[str] | None = None
    host_placement: Literal["beside", "over"] | None = None
    host_gap: int | None = None

    # Shared overrides
    parts: list[PartSpec] | None = None
    predicates: dict[str, Any] | None = None
    # Replaces `properties.default` wholesale, the way `parts` does: a
    # variant specializes the base rather than adding to it.
    properties: list[str] | None = None


class Properties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default: list[str] = Field(default_factory=list)
    variants: dict[str, Variant] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_semantic_names(self) -> Properties:
        for name in self.default:
            reject_underscore(name, "Property")
        for name, variant in self.variants.items():
            reject_underscore(name, "Variant")
            for property_name in variant.properties or ():
                reject_underscore(property_name, "Property")
        return self


class Definition(BaseModel):
    """What a type of item or asset is: its properties and their variants, its parts, and the predicates it starts with."""

    model_config = ConfigDict(extra="forbid")

    properties: Properties = Field(default_factory=Properties)
    parts: list[PartSpec] = Field(default_factory=list)
    predicates: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_openable(self) -> Definition:
        """A part behind a lid needs the lid, which the `openable` property gives."""
        kind = type(self).__name__
        if any(spec.behind_lid for spec in self.parts) and "openable" not in self.properties.default:
            raise ValueError(f"{kind} parts with behind_lid=true require the 'openable' property, which gives the door")
        for name, variant in self.properties.variants.items():
            if not (variant.parts and any(spec.behind_lid for spec in variant.parts)):
                continue
            # A variant that states its own properties replaces the base list, so it may bring `openable`
            # the base has no use for: a baking tray is open, the foam tray from the meat counter is under film.
            properties = self.properties.default if variant.properties is None else variant.properties
            if "openable" not in properties:
                raise ValueError(f"{kind} variant '{name}' parts with behind_lid=true require the 'openable' property")
        return self

    def with_variants(self, modifiers: list[str]) -> Definition:
        """The definition its named variants override, in order; a modifier that names no variant changes nothing."""
        result = self.model_copy(deep=True)
        for modifier in modifiers:
            variant = self.properties.variants.get(modifier)
            if variant is None:
                continue
            for field in variant.model_fields_set:
                # `properties` is a plain list on the variant and a Properties on the definition.
                if field == "properties":
                    result.properties.default = list(variant.properties or ())
                elif field in type(result).model_fields:
                    setattr(result, field, getattr(variant, field))
        return result

    def starting(self, modifiers: Iterable[str] = (), properties: Iterable[str] | None = None) -> dict:
        """The predicates an object of this type starts with: its properties, the modifiers of its name, any extra, and its given predicates."""
        merged = list(dict.fromkeys(prop for group in (self.properties.default, modifiers, properties) for prop in group or () if prop))
        return _facts(merged, self.predicates)


class ItemDef(Definition):
    """A type of item: what a hand can carry."""


class AssetDef(Definition):
    width: int = 1
    height: int = 1
    passable: bool = True
    tall: bool = False
    free_sides: int = 0
    wall_side: str | None = None
    host_types: list[str] = Field(default_factory=list)
    # Whether this asset stands next to its parent or hangs on the wall over it.
    host_placement: Literal["beside", "over"] = "beside"
    # Cells left between the two: a dining chair tucks in, an armchair does not.
    host_gap: int = 0


class DemandSpec(BaseModel):
    """Inclusive quantity range for an item type, and what rides inside it.

    `contains` is the only way anything in the baseline scene ends up inside
    anything else. It is declared rather than inferred on purpose: a placer free
    to nest at random would start dropping apples into frying pans.
    """

    model_config = ConfigDict(extra="forbid")

    min: int = 0
    max: int = 0
    # Asset types this item may rest on, when "wherever the allow-list permits"
    # is too loose to be plausible — a fruit bowl belongs on the table.
    assets: list[str] = Field(default_factory=list)
    # Part types this item may rest on, when only some parts of those assets will do: cutlery lives in the drawer.
    parts: list[str] = Field(default_factory=list)
    # Drawn once for the dwelling, or once for everybody who lives in it: a
    # house keeps one kettle however many share it, and a place setting each.
    per_resident: bool = False
    # Never fewer than this, whoever lives here: somebody living alone still
    # owns enough crockery to lay the table for guests.
    floor: int = 0
    contains: dict[str, DemandSpec] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _coerce_scalar(cls, data: Any) -> Any:
        if isinstance(data, int) and not isinstance(data, bool):
            return {"min": data, "max": data}
        return data

    @model_validator(mode="after")
    def _check_bounds(self) -> DemandSpec:
        if self.min < 0 or self.max < 0:
            raise ValueError("DemandSpec bounds must be >= 0")
        if self.min > self.max:
            raise ValueError(f"DemandSpec min ({self.min}) must be <= max ({self.max})")
        return self

    def sample(self, rng: Any) -> int:
        return rng.randint(self.min, self.max)


class Inventory(BaseModel):
    """Shared baseline inventory requirements, one table per scene domain."""

    model_config = ConfigDict(extra="forbid")

    per_household: dict[str, DemandSpec] = Field(default_factory=dict)
    per_office: dict[str, DemandSpec] = Field(default_factory=dict)

    def for_domain(self, domain: str) -> dict[str, DemandSpec]:
        """Return the baseline demand declared for a scene domain."""
        return {"home": self.per_household, "office": self.per_office}.get(domain, {})


ASSET_KIND, ITEM_KIND = "asset", "item"


class Catalog(BaseModel):
    """Every type of asset, item and part, and the stock a house keeps."""

    assets: dict[str, AssetDef] = Field(default_factory=dict)
    items: dict[str, ItemDef] = Field(default_factory=dict)
    parts: dict[str, PartDef] = Field(default_factory=dict)
    inventory: Inventory = Field(default_factory=Inventory)
    # Compound types with their variants applied, by name: building one copies the whole definition.
    _compounds: dict[tuple[str, str], Definition] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def _check_names(self) -> Catalog:
        """Type names are single atoms, and every item a part takes is a known item; an unknown one is warned of."""
        for name in self.assets:
            reject_underscore(name, "Asset type")
        for name in self.items:
            reject_underscore(name, "Item type")
        for owner, definition in [*self.assets.items(), *self.items.items()]:
            groups = [(owner, definition.parts)] + [(f"{owner}.{name}", variant.parts) for name, variant in definition.properties.variants.items() if variant.parts]
            for where, parts in groups:
                for item_type in {item_type for part in parts for item_type in part.items}:
                    if self.split_item(item_type)[0] not in self.items:
                        warnings.warn(f"Part of '{where}' references unknown item type '{item_type}'", stacklevel=2)
        return self

    def split_asset(self, asset_type: str) -> tuple[str, list[str]]:
        """A compound asset type's base type and its modifiers."""
        return split_compound(asset_type, set(self.assets))

    def split_item(self, item_type: str) -> tuple[str, list[str]]:
        """A compound item type's base type and its modifiers."""
        return split_compound(item_type, set(self.items))

    def asset(self, asset_type: str) -> AssetDef:
        """The definition of a compound asset type, its variants applied."""
        key = (ASSET_KIND, asset_type)
        if key not in self._compounds:
            base, modifiers = self.split_asset(asset_type)
            self._compounds[key] = self.assets[base].with_variants(modifiers) if modifiers else self.assets[base]
        return self._compounds[key]

    def item(self, item_type: str) -> ItemDef:
        """The definition of a compound item type, its variants applied."""
        key = (ITEM_KIND, item_type)
        if key not in self._compounds:
            base, modifiers = self.split_item(item_type)
            self._compounds[key] = self.items[base].with_variants(modifiers) if modifiers else self.items[base]
        return self._compounds[key]
