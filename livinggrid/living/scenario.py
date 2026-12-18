"""What a scenario declares, its actors, props and episodes, and whether an entity answers a prop."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from livinggrid.core.world import Entity
from livinggrid.household.catalog import Catalog, PersonaInner
from livinggrid.household.model.agents import PRESENT
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.keys import Key

from .persona import PERSON

if TYPE_CHECKING:
    from .episode import Episode


EpisodeFactory = Callable[["ScenarioContext"], "Episode"]


@dataclass(frozen=True)
class Actor:
    """An actor slot: the traits its agent carries, and the person it is when the slot names one."""

    traits: tuple[str, ...] = ()
    name: str | None = None

    def fits(self, state: HouseWorld, agent_id: int) -> bool:
        """Whether an agent fills this slot: present when the slot asks it, the named agent, a person with every trait."""
        agent = state.entities[agent_id]
        traits = [trait for trait in self.traits if trait != PRESENT]
        if PRESENT in self.traits and not PRESENT.has(agent):
            return False
        if traits and not PERSON.has(agent):
            return False
        return self.name in (None, agent.name) and all(trait in agent.predicates for trait in traits)


class Scenario:
    name: str = ""
    description: str = ""
    scenes: tuple[str, ...] = ("home",)
    actors: tuple[Actor, ...] = ()
    props: tuple[Prop, ...] = ()
    episodes: tuple[EpisodeFactory, ...] = ()
    gaps: tuple[int, ...] = (0,)
    repeats: int = 1
    # Whose cooldown `gaps` is. A habit belongs to a person — one shower each,
    # one breakfast each — so the gap is measured per actor by default. An
    # errand done on behalf of the house is not repeated by the next person to
    # be free, so those declare a shared one.
    shared_gap: bool = False

    @property
    def loops(self) -> bool:
        """Whether the scenario repeats indefinitely."""
        return self.repeats < 0

    @property
    def owned_slots(self) -> frozenset[int]:
        """Actor slots fixed by staged ownership or a physical name tag."""
        return frozenset(role for prop in self.props for role in (prop.owner_role, prop.name_tag_role) if role is not None)

    def check(self) -> None:
        """Raise ``ValueError`` when a prop declaration is malformed or its ``same_room_as`` names no earlier asset prop.

        A co-located group is one level deep — an anchor may not itself be co-located — which rules out chains and cycles with one check.
        """
        by_key: dict[str, Prop] = {}
        for prop in self.props:
            prop.check(self.name)
            if prop.key in by_key:
                raise ValueError(f"scenario {self.name!r} declares duplicate prop key {prop.key!r}")
            by_key[prop.key] = prop
        for prop in self.props:
            if prop.same_room_as is None:
                continue
            prefix = f"scenario {self.name!r} prop {prop.key!r} same_room_as references {prop.same_room_as!r}"
            anchor = by_key.get(prop.same_room_as) if prop.same_room_as != prop.key else None
            if anchor is None:
                raise ValueError(f"{prefix}, which is not another declared prop")
            if anchor.kind != "asset":
                raise ValueError(f"{prefix}, which is not an asset prop")
            if anchor.same_room_as is not None:
                raise ValueError(f"{prefix}, which is itself co-located; groups are one level deep, so name the anchor directly")
            if list(by_key).index(anchor.key) > list(by_key).index(prop.key):
                raise ValueError(f"{prefix}, which is declared after it")


@dataclass
class ScenarioContext:
    """What one scenario run is bound to: its actors, its props and where staging put them, and the people's personas."""

    actors: list[int] = field(default_factory=list)
    # The scenario these bindings were staged for. Episodes read their own prop
    # declarations through it, so what a key stands for stays written down once,
    # in `Scenario.props`.
    scenario: Scenario | None = None
    props: dict[str, list[int]] = field(default_factory=dict)
    # Where staging put each item prop, parallel to `props`. an item's parent is
    # overwritten on pickup, so the part a kit belongs on can only be read
    # while the scene is still untouched — it is a fact about the staging, not
    # about the moment an episode happens to start.
    homes: dict[str, list[int | None]] = field(default_factory=dict)
    # The persona of each person, by agent id: what the scene's configuration says of them.
    personas: dict[int, PersonaInner] = field(default_factory=dict)
    # Compound type names in prop declarations are resolved against the scene's catalog.
    catalog: Catalog | None = None

    def declaration(self, key: str) -> Prop:
        """The prop declaration this key was staged from."""
        for prop in self.scenario.props:
            if prop.key == key:
                return prop
        raise KeyError(f"scenario {self.scenario.name!r} declares no prop {key!r}")


@dataclass
class ScenarioRun:
    """One scenario bound to its cast, and how far it has got: the pass under way and what is left of it."""

    scenario: Scenario
    ctx: ScenarioContext
    episodes: list[Episode] = field(default_factory=list)
    episode_index: int = 0
    runs_left: int = 1
    # When each actor last finished an episode of *this* scenario. Per actor
    # rather than per run, because a household run is recast every pass: one
    # tick for the whole run would let the person who just ate be served again
    # the moment somebody else's plate was cleared.
    last_finished: dict[int, int] = field(default_factory=dict)
    # The agents each actor slot may be cast from.
    candidates: tuple[tuple[int, ...], ...] = ()

    def new_pass(self) -> None:
        """Start the scenario over with fresh episodes, each following on from the one before it."""
        self.episodes = [factory(self.ctx) for factory in self.scenario.episodes]
        for previous, episode in zip(self.episodes, self.episodes[1:]):
            episode.previous = previous
        self.episode_index = 0


POLICIES = frozenset({"require", "reuse_or_spawn", "always_spawn"})
_STRING_TUPLES = ("types", "properties", "lacks", "rooms", "assets", "part_types")


@dataclass(frozen=True)
class Prop:
    """One declared prop.

    Staging checks it once with ``check`` and then narrows it with
    ``dataclasses.replace`` as it resolves roles and types.
    """

    key: str
    kind: str = "item"
    type: str = ""
    types: tuple[str, ...] = ()
    count: int = 1
    properties: tuple[str, ...] = ()
    # Predicates the prop must not hold: a raw egg lacks `fried`.
    lacks: tuple[str, ...] = ()
    states: Mapping[str, Any] = field(default_factory=dict)
    rooms: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()
    part_types: tuple[str, ...] = ()
    # Put away inside the asset, out on it, or either when None.
    inside: bool | None = False
    policy: str | None = None
    owner: str | None = None
    owner_role: int | None = None
    name_tag_role: int | None = None
    exclusive: bool = False
    same_room_as: str | None = None
    floor_near: str | None = None
    stowable_in: str | None = None
    fits_in: str | None = None
    part_item_type: str | None = None
    state_refs: Mapping[str, str] = field(default_factory=dict)
    # The scenario or persona that stages the prop: `scenario:<name>:prop:<key>`, `persona:<name>:essential`.
    origin: str = ""
    exclude_item_ids: frozenset[int] = frozenset()
    exclude_asset_ids: frozenset[int] = frozenset()

    @property
    def spawn_policy(self) -> str:
        if self.policy is not None:
            return self.policy
        if self.floor_near is not None:
            return "always_spawn"
        return "require" if self.kind == "asset" else "reuse_or_spawn"

    def check(self, scenario: str) -> None:
        """Raise ``ValueError`` when the declaration is malformed."""
        problem = self._problem()
        if problem:
            raise ValueError(f"scenario {scenario!r} prop {self.key!r} {problem}")

    def _problem(self) -> str | None:
        """What makes this declaration malformed, if anything."""
        # A lone string where a tuple belongs would be read letter by letter.
        if any(isinstance(getattr(self, name), str) for name in _STRING_TUPLES):
            return f"names {[n for n in _STRING_TUPLES if isinstance(getattr(self, n), str)]} with one string, not a tuple"
        if self.kind not in {"item", "asset"}:
            return f"has unknown kind {self.kind!r}; expected 'item' or 'asset'"
        if self.count < 1:
            return f"count must be positive, got {self.count!r}"
        if self.policy is not None and self.policy not in POLICIES:
            return f"has unknown policy {self.policy!r}"
        if self.owner is not None and self.owner_role is not None:
            return "cannot declare both owner and owner_role"
        if self.type and (self.types or self.stowable_in or self.fits_in):
            return "cannot declare type together with types, stowable_in or fits_in"
        if not self.type and not self.types and not self.stowable_in and not self.fits_in:
            return "declares no type"
        if self.kind == "asset":
            return self._asset_problem()
        if self.same_room_as is not None:
            return "declares same_room_as but is not an asset prop; only an asset has a room"
        if self.part_item_type is not None:
            return "is an item prop; part_item_type describes an asset"
        if self.stowable_in and self.fits_in:
            return "cannot declare both stowable_in and fits_in; they name different placements"
        if self.stowable_in and (self.rooms or self.assets or self.inside is not False
                                 or self.policy is not None or self.exclusive):
            return (f"is stowed inside {self.stowable_in!r}, so the container decides where it "
                    "sits; it cannot also declare rooms, assets, inside, policy or exclusive")
        if self.floor_near and (self.rooms or self.assets or self.part_types
                                or self.inside is not False or self.stowable_in or self.fits_in
                                or self.spawn_policy != "always_spawn"):
            return "uses floor_near, so it accepts only type/types, count, states, properties and owner"
        return None

    def _asset_problem(self) -> str | None:
        if self.exclusive:
            return ("cannot be exclusive: asset is scarce and shared by construction — a "
                    "house has one washing machine, and two scenarios may both need it")
        if self.name_tag_role is not None:
            return f"has invalid name_tag_role {self.name_tag_role!r}: only items carry tags"
        if self.stowable_in or self.fits_in or self.floor_near:
            return "is an asset prop and cannot declare stowable_in, fits_in or floor_near"
        if self.assets or self.part_types or self.inside is not False or self.state_refs:
            return "is an asset prop; assets, part_types, inside and state_refs place items"
        return None


def is_placed(state: HouseWorld, item_id: int) -> bool:
    """Whether an item lies somewhere in the scene rather than in a hand."""
    return kind(state.object(item_id).root) != AGENT


def matches(state: HouseWorld, entity: Entity, has: Iterable[str] = (), states: dict[Key, object] | None = None, lacks: Iterable[str] = ()) -> bool:
    """Whether an entity carries every property, holds every state at its value, and lacks the rest; its lid answers for what a lid holds."""
    kept = (key.of(state.object(entity.id).bearer(key)) == value for key, value in (states or {}).items())
    missing = (key not in state.object(entity.id).bearer(key).predicates for key in lacks)
    return all(prop in entity.predicates for prop in has) and all(kept) and all(missing)


def items_of_type(state: HouseWorld, item_type: str, *, has: Iterable[str] = (), lacks: Iterable[str] = (), states: dict | None = None) -> list[int]:
    """Ids of placed items of a type matching the property and state filters."""
    return [
        item.id
        for item in state.of(ITEM)
        if item.name == item_type and is_placed(state, item.id) and matches(state, item, has, states, lacks)
    ]


def assets_of_type(state: HouseWorld, asset_type: str, *, has: Iterable[str] = (), lacks: Iterable[str] = (), states: dict | None = None) -> list[int]:
    """Ids of assets of a type matching the property and state filters."""
    return [asset.id for asset in state.of(ASSET) if asset.name == asset_type and matches(state, asset, has, states, lacks)]
