"""A scene: the house plan, the types of room in it, the people who live there and the agents on stage."""

from __future__ import annotations

from datetime import time

import warnings

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .definitions import Catalog, reject_underscore


class AssetRequirement(BaseModel):
    """How many of an asset a room gets: always `count`, at most `up_to`."""

    model_config = ConfigDict(extra="forbid")

    asset_type: str
    count: int = 1
    up_to: int | None = None


class RoomVariant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assets: list[AssetRequirement] = Field(default_factory=list)
    properties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_property_names(self) -> RoomVariant:
        for name in self.properties:
            reject_underscore(name, "Room property")
        return self


class RoomDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_type: str
    default_assets: list[AssetRequirement] = Field(default_factory=list)
    properties: list[str] = Field(default_factory=list)
    variants: dict[str, RoomVariant] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_semantic_names(self) -> RoomDef:
        reject_underscore(self.room_type, "Room type")
        for name in self.properties:
            reject_underscore(name, "Room property")
        for name in self.variants:
            reject_underscore(name, "Room variant")
        return self

    def with_variants(self, modifiers: list[str]) -> RoomDef:
        """The room its named variants specialize: an asset type a variant names replaces the base count, so `main`
        living rooms have three sofas, not the base one plus three; asset types it is silent about are inherited."""
        assets = {req.asset_type: req for req in self.default_assets}
        properties = [*self.properties, *modifiers]
        for modifier in modifiers:
            variant = self.variants.get(modifier)
            if variant is not None:
                assets.update({req.asset_type: req for req in variant.assets})
                properties.extend(variant.properties)
        result = self.model_copy(deep=True)
        if modifiers:
            result.default_assets = list(assets.values())
            result.properties = properties
        return result


class GridConfig(BaseModel):
    rows: int
    cols: int


class RoomRef(BaseModel):
    """Reference to a uniquely named room and its catalog type."""

    name: str
    type: str
    relative_size: float = 0.1
    width_to_height_ratio: float = 1.0


class Connection(BaseModel):
    rooms: list[str]
    no_wall: bool = False


class HouseDef(BaseModel):
    grid: GridConfig
    rooms: list[RoomRef]
    connections: list[Connection] = Field(default_factory=list)
    # Places a single shop shelf outdoors, so a
    # supply scenario has somewhere to stage a finite stock of groceries.
    shop: bool = False
    # Places a bin outdoors too, which is where full bin bags go: a
    # household that never carries its rubbish out fills its kitchen bin and
    # eventually cannot throw anything away at all.
    kerbside_bin: bool = False


# --- Persona inner: routines/schedule/hobby ---


class TimeWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: time  # "HH:MM"
    end: time  # May wrap past midnight


class ScheduleBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity: str  # Activity name
    window: TimeWindow
    room: str  # room_type
    asset: str  # Target asset type


class Presence(BaseModel):
    """Arrival and departure configuration for a non-resident persona."""

    model_config = ConfigDict(extra="forbid")

    arrive_window: TimeWindow
    leave_window: TimeWindow
    entry_room: str  # Arrival room type


class PersonaInner(BaseModel):
    """Persona traits, possessions, schedule, and presence configuration."""

    model_config = ConfigDict(extra="allow")

    schedule: list[ScheduleBlock] = Field(default_factory=list)
    predicates: list[str] = Field(
        default_factory=list
    )  # static traits scenarios cast against (e.g. "solderer", "cook")
    personal_items: list[str] = Field(default_factory=list)  # Personal item type declarations
    presence: Presence | None = None
    essentials: list[str] = Field(default_factory=list)  # Required asset types
    shares_bed_with: str | None = None  # Persona sharing the bed

    @model_validator(mode="after")
    def _check_predicate_names(self) -> PersonaInner:
        for name in self.predicates:
            reject_underscore(name, "Persona predicate")
        return self


class PersonaDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    persona: PersonaInner = Field(default_factory=PersonaInner)


class AgentRef(BaseModel):
    """An agent of the scene: who it is, where it starts, how many hands it has, and what it reaches and sees."""

    name: str
    initial_room: str
    hands: int = 2
    # What it reaches and sees: a shape, `{rect: [wide, deep]}`, `{cone: rows}`, `{disc: radius}` or
    # `{cells: [[ahead, aside], ...]}`; sight may instead be an extent: `room`, `next_room` or `house`.
    # Unset, an agent's own.
    reach: str | None = None
    sight: str | None = None

    @field_validator("reach", "sight", mode="before")
    @classmethod
    def _shape(cls, value: object) -> object:
        """A shape written as a mapping, as the predicate holds it: `{rect: [3, 2]}` is `rect 3x2`."""
        if not isinstance(value, dict):
            return value
        if len(value) != 1:
            raise ValueError(f"a shape names one form, got {value!r}")
        [(form, size)] = value.items()
        if form == "rect":
            size = "x".join(map(str, size))
        elif form == "cells":
            size = " ".join(f"{ahead},{aside}" for ahead, aside in size)
        return f"{form} {size}"


class SceneDef(BaseModel):
    name: str = ""
    house: str
    domain: str = "home"  # "home" | "office": baseline inventory and routines
    agents: list[AgentRef] = Field(default_factory=list)
    @property
    def labels(self) -> set[str]:
        """What `Scenario.scenes` may name: the domain, the scene and its base scene.

        Predicates before the base only pick the house file: `porch_big` is a `big`.
        """
        return {self.domain, self.name, self.name.rsplit("_", 1)[-1]}


class SceneConfig(BaseModel):
    scene: SceneDef
    house: HouseDef
    # Rooms this scene instantiates, keyed by instance name.
    rooms: dict[str, RoomDef] = Field(default_factory=dict)
    # Every room name a declaration may use — each catalog room type and each
    # of its variant-qualified forms — whether or not this scene uses it.
    # Compound inventory keys are resolved against this vocabulary, so a key
    # naming a room the scene lacks resolves to nothing instead of turning its
    # room name into an item property.
    room_types: set[str] = Field(default_factory=set)
    personas: dict[str, PersonaDef] = Field(default_factory=dict)
    catalog: Catalog = Field(default_factory=Catalog)

    @model_validator(mode="after")
    def _check_references(self) -> SceneConfig:
        """Every agent starts in a room of the house and every room asks for known assets; what is amiss is warned of."""
        titles = {room.name for room in self.house.rooms}
        for agent in self.scene.agents:
            if agent.initial_room not in titles:
                warnings.warn(f"Agent '{agent.name}' initial_room '{agent.initial_room}' not found in house rooms: {titles}", stacklevel=2)
        for title, room in self.rooms.items():
            for req in room.default_assets:
                if self.catalog.split_asset(req.asset_type)[0] not in self.catalog.assets:
                    warnings.warn(f"Room '{title}': asset_type '{req.asset_type}' not found in catalog", stacklevel=2)
        return self


def split_room_prefix(modifiers: list[str], known_rooms: set[str]) -> tuple[str | None, list[str]]:
    """The room a compound key names, and the modifiers left over for the item.

    The room comes first and may be several words, so the longest leading match
    wins: ``master_bedroom_alarm-clock`` is the master bedroom's clock, not a
    ``master`` clock in any bedroom.
    """
    for size in range(len(modifiers), 0, -1):
        name = "_".join(modifiers[:size])
        if name in known_rooms:
            return name, modifiers[size:]
    return None, modifiers
