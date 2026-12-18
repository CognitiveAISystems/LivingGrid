"""The prop master: every thing a run needs, from the assets a layout must hold to the props each scenario run is bound to."""

from __future__ import annotations

import logging
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from livinggrid.core.world import Entity
from livinggrid.generation import SceneGenerationError
from livinggrid.household.catalog import PersonaDef, SceneConfig, split_compound, split_room_prefix
from livinggrid.household.model.graph import ASSET, ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.places import TITLE

from ..persona import PERSON
from ..scenario import Prop, Scenario, ScenarioRun, is_placed
from .assets import Assets
from .items import Items

log = logging.getLogger(__name__)

# Asset a persona keeps to itself even when that leaves it without one. Everything
# else a schedule names prefers a free instance but falls back to sharing.
EXCLUSIVE_ASSETS = frozenset({"bed"})


@dataclass
class _RunBinding:
    """Accumulating result of binding one scenario run's props."""

    run: ScenarioRun
    bound_ids: set[int] = field(default_factory=set)


class PropMaster:
    """Provide every thing the scene's people and scenarios need, finding it or making it, and record where each came from.

    Before the layout it orders the assets scenarios spawn; once the scene
    stands it gives each person their belongings and binds each scenario run's
    declared props to objects of the scene.

    Two kinds of failure are kept apart, because callers act on them
    differently.  A malformed declaration is a bug in the scenario and raises
    ``ValueError``: no seed makes it satisfiable.  A declaration that is
    well-formed but finds no room, asset or compatible part in *this*
    scene raises :class:`SceneGenerationError`, the narrow retry boundary the
    scene builder reseeds on.
    """

    def __init__(self, state: HouseWorld, config: SceneConfig, rng: random.Random, origins: dict[int, str]) -> None:
        self._state = state
        self._config = config
        self._rng = rng
        self._assets = Assets(state, config.catalog)
        self._items = Items(state, config, rng, origins, self._assets)
        # Objects one scenario asked to keep to itself, for the whole scene.
        self._exclusive_ids: set[int] = set()

    @staticmethod
    def order(room_assets: dict[str, dict[str, int]], config: SceneConfig, scenarios: Iterable[type[Scenario] | Scenario]) -> None:
        """Add the assets scenarios spawn, so the layout sizes rooms for it.

        An asset prop with `always_spawn` joins the first room its `rooms` names;
        `reuse_or_spawn` does so only when none of those rooms already has the type.
        """
        for scenario in scenarios:
            if not config.scene.labels & set(scenario.scenes):
                continue
            for prop in scenario.props:
                policy = prop.spawn_policy
                if prop.kind != "asset" or policy not in {"always_spawn", "reuse_or_spawn"}:
                    continue
                wanted = set(prop.rooms)
                room_ids = [
                    room_id
                    for room_id, room in sorted(config.rooms.items())
                    if room_id in wanted
                    or split_compound(room.room_type, config.room_types)[0] in wanted
                ]
                if not room_ids:
                    raise SceneGenerationError(
                        f"scenario {scenario.name!r} spawns {prop.type!r} in {sorted(wanted)}, "
                        "which this house does not have"
                    )
                if policy == "reuse_or_spawn" and any(
                    prop.type in room_assets.get(room_id, {}) for room_id in room_ids
                ):
                    continue
                assets = room_assets.setdefault(room_ids[0], {})
                assets[prop.type] = assets.get(prop.type, 0) + prop.count

    def equip(self, persona: PersonaDef) -> None:
        """Give a person the assets their schedule names, claimed in their name, and the belongings they list."""
        self._bind_essentials(persona)
        self._spawn_personal_items(persona)

    def stage(self, runs: Iterable[ScenarioRun]) -> None:
        """Bind each run's declared props to objects of the scene, in declaration order; a ``same_room_as`` group binds with its anchor."""
        for run in runs:
            scenario = run.scenario
            scenario.check()
            for decl in scenario.props:
                self._check_rooms(decl.rooms)
            by_key = {decl.key: decl for decl in scenario.props}
            groups: dict[str, list[Prop]] = {}
            for decl in scenario.props:
                if decl.same_room_as is not None:
                    groups.setdefault(decl.same_room_as, [by_key[decl.same_room_as]]).append(decl)
            binding = _RunBinding(run)
            for decl in scenario.props:
                if decl.key in groups:
                    self._bind_colocated(binding, groups[decl.key])
                elif decl.same_room_as is None:
                    self._bind(binding, decl)
            self._resolve_state_refs(binding, list(scenario.props))

    def _resolve_state_refs(self, binding: _RunBinding, declarations: list[Prop]) -> None:
        """Bind declared item-state references after all concrete props exist."""
        props = binding.run.ctx.props
        planned = []
        for decl in declarations:
            for field_name, key in decl.state_refs.items():
                targets = props.get(key, ())
                if len(targets) != 1:
                    raise ValueError(f"state_refs requires one concrete prop for {key!r}")
                for entity_id in props[decl.key]:
                    entity = self._state.entities.get(entity_id)
                    if kind(entity) != ITEM:
                        raise ValueError("state_refs may initialize item states only")
                    planned.append((entity, field_name, targets[0]))
        for entity, field_name, target in planned:
            entity.predicates[field_name] = target

    def _bind(self, binding: _RunBinding, decl: Prop, room_id: int | None = None) -> None:
        """Bind one declared prop and record its ids in the run context.

        ``room_id`` pins an asset prop to one concrete room, which is how a
        ``same_room_as`` group lands its members together. It replaces the declared
        ``rooms`` rather than narrowing them, the candidate room having already
        passed every member's allow-list.

        ``exclusive`` marks a prop no other scenario may share: it binds an object
        nobody else claimed and places it where the fullest phrase a request can
        build — type, asset, room — names it alone. A scenario grading one device
        over hours needs both, or another task's act on the neighbouring lamp reads
        as its own.
        """
        run = binding.run
        decl = replace(
            decl,
            owner=self._resolve_owner(decl, run),
            owner_role=None,
            properties=(*decl.properties, *self._name_tag(decl, run)),
            origin=f"scenario:{run.scenario.name}:prop:{decl.key}",
        )
        if decl.floor_near is not None:
            anchors = run.ctx.props.get(decl.floor_near, ())
            if len(anchors) != 1:
                raise ValueError(f"floor_near requires one earlier bound prop: {decl.floor_near!r}")
            ids = self._items.floor(decl, anchors[0])
            run.ctx.homes[decl.key] = [None] * len(ids)
        elif decl.kind == "asset":
            # Excluded first: the draw binds through `Assets.bind`, so
            # it must already see which assets earlier props took.
            decl = replace(
                decl,
                rooms=decl.rooms if room_id is None else (TITLE.of(self._state.entities[room_id]),),
                exclude_asset_ids=frozenset(binding.bound_ids),
            )
            ids = self._assets.bind(self._resolve_asset_type(run, decl))
        else:
            if decl.stowable_in is not None:
                containers, choices = self._container_choices(run, decl, decl.stowable_in)
                ids = self._items.stow(replace(decl, type=self._rng.choice(choices)), containers)
            else:
                decl = self._resolve_item_type(run, decl)
                excluded = self._items.ambiguous_assets(decl.type) if decl.exclusive else set()
                ids = self._items.ensure(replace(
                    decl,
                    exclude_item_ids=frozenset(binding.bound_ids | self._exclusive_ids),
                    exclude_asset_ids=decl.exclude_asset_ids | excluded,
                ))
            run.ctx.homes[decl.key] = [self._state.parent(item_id) for item_id in ids]
        run.ctx.props[decl.key] = ids
        binding.bound_ids.update(ids)
        if decl.exclusive:
            self._exclusive_ids.update(ids)

    def _role_name(self, decl: Prop, run: ScenarioRun, role: int, field_name: str) -> str:
        """The persona name of the actor a declared role index points at."""
        if role >= len(run.ctx.actors):
            raise ValueError(
                f"scenario {run.scenario.name!r} prop {decl.key!r} has invalid {field_name} {role!r}"
            )
        actor = self._state.entities[run.ctx.actors[role]]
        name = actor.name if PERSON.has(actor) else None
        if not name:
            raise ValueError(
                f"scenario {run.scenario.name!r} prop {decl.key!r} {field_name} "
                f"{role} has no persona name"
            )
        return name

    def _resolve_owner(self, decl: Prop, run: ScenarioRun) -> str | None:
        """The owner's persona name, from ``owner`` or the ``owner_role`` index."""
        if decl.owner_role is None:
            return decl.owner
        return self._role_name(decl, run, decl.owner_role, "owner_role")

    def _name_tag(self, decl: Prop, run: ScenarioRun) -> tuple[str, ...]:
        """The physical name-tag property a ``name_tag_role`` declares, kept apart from ownership."""
        if decl.name_tag_role is None:
            return ()
        name = self._role_name(decl, run, decl.name_tag_role, "name_tag_role")
        tag = re.sub(r"[^\w-]+", "-", name).strip("-")
        if not tag:
            raise ValueError(
                f"scenario {run.scenario.name!r} prop {decl.key!r} name tag role has no usable persona name"
            )
        return (f"name-tag-{tag}",)

    def _bind_colocated(self, binding: _RunBinding, group: list[Prop]) -> None:
        """Bind an asset prop and its ``same_room_as`` dependents into one room.

        Rooms are tried in a seeded shuffle and the first that hosts the whole
        group wins. A failed attempt costs only the scan: every member is an
        asset prop, and ``Assets.bind`` reads state without mutating it.
        """
        keys = [member.key for member in group]
        allowed = [set(member.rooms) for member in group]
        candidates = [
            room_id
            for room_id, room in ((room.id, room) for room in self._state.house.rooms)
            if all(not names or room.names & names for names in allowed)
        ]
        self._rng.shuffle(candidates)
        for room_id in candidates:
            saved_ids = set(binding.bound_ids)
            try:
                for member in group:
                    self._bind(binding, member, room_id)
            except SceneGenerationError:
                binding.bound_ids = saved_ids
                for key in keys:
                    binding.run.ctx.props.pop(key, None)
                continue
            return
        raise SceneGenerationError(
            f"scenario {binding.run.scenario.name!r} props {keys} must share one "
            f"room; no room in this scene hosts them all"
        )

    def _resolve_item_type(self, run: ScenarioRun, decl: Prop) -> Prop:
        """Draw one concrete ``type`` the current scene can actually host.

        ``types`` lists every acceptable type; ``fits_in`` narrows them to what an
        already-bound container accepts. The prop is placed on a scene asset and
        only borrows the allow-list to pick a type it could later be filed into —
        the container itself is barred as a source so the task cannot start already
        done. (``stowable_in`` props are staged inside the container instead.)
        """
        if not decl.types and decl.fits_in is None:
            return decl
        choices = decl.types
        if decl.fits_in is not None:
            container_ids, choices = self._container_choices(run, decl, decl.fits_in)
            decl = replace(decl, exclude_asset_ids=frozenset(container_ids))
        viable = self._items.viable_types(choices, decl)
        if not viable:
            raise SceneGenerationError(
                f"scenario {run.scenario.name!r} prop {decl.key!r}: this scene can host "
                f"none of the types {choices}; every gated domain needs at least one"
            )
        return replace(decl, type=self._rng.choice(viable), types=())

    def _container_choices(
        self, run: ScenarioRun, decl: Prop, container_key: str
    ) -> tuple[list[int], tuple[str, ...]]:
        """Resolve a container reference to its ids and the types it can take.

        Shared by ``stowable_in`` and ``fits_in``: both draw from the same
        allow-list, and only differ in what they do with the ids afterwards.
        """
        container_ids = run.ctx.props.get(container_key)
        if not container_ids:
            raise ValueError(
                f"scenario {run.scenario.name!r} prop {decl.key!r} references "
                f"{container_key!r}, which is not an earlier bound prop"
            )
        accepted = self._items.stowable_types(container_ids)
        narrowed = (
            tuple(t for t in decl.types if self._items.stowable(t, accepted)) if decl.types else accepted
        )
        if not narrowed:
            raise SceneGenerationError(
                f"scenario {run.scenario.name!r} prop {decl.key!r}: the container bound to "
                f"{container_key!r} accepts none of the declared types"
            )
        return list(container_ids), narrowed

    def _resolve_asset_type(self, run: ScenarioRun, decl: Prop) -> Prop:
        """Draw one concrete asset ``type`` the whole declaration can bind.

        ``Assets.bind`` is the authority on what a declaration accepts, so the
        draw asks it rather than re-deriving a weaker predicate of its own: a
        type standing in some other room, or with its drawers already full, is
        not a type this prop can bind. The call reads state without mutating it,
        so trying a candidate costs only the scan.
        """
        if not decl.types:
            return decl
        viable: list[str] = []
        for candidate in decl.types:
            try:
                self._assets.bind(replace(decl, type=candidate))
            except SceneGenerationError:
                continue
            viable.append(candidate)
        if not viable:
            raise SceneGenerationError(
                f"scenario {run.scenario.name!r} asset prop {decl.key!r}: this scene binds "
                f"none of the types {decl.types}; every gated domain needs at least one"
            )
        return replace(decl, type=self._rng.choice(viable), types=())

    def _check_rooms(self, rooms: tuple[str, ...]) -> None:
        """Validate room references against the catalog's room vocabulary.

        A name is checked for being *spellable*, not for being present: a
        declaration may list rooms from several domains — ``("kitchen",
        "office-kitchen")`` — and the ones this house lacks simply match
        nothing.  A name whose base type no catalog room defines is a typo, and
        no seed will fix it, so it raises ``ValueError`` rather than the
        retryable :class:`SceneGenerationError` the reseed loop absorbs.

        A concrete scene room id is spellable too — :meth:`Room.names` answers to
        it — which is how a ``same_room_as`` group pins its members to one room.
        """
        known_types = self._config.room_types
        unknown = [
            name
            for name in rooms
            if name not in self._config.rooms
            and name not in {room.title for room in self._state.house.rooms}
            and split_compound(name, known_types)[0] not in known_types
        ]
        if unknown:
            raise ValueError(
                f"rooms {unknown} name no known room type; known types: {sorted(known_types)}"
            )

    def _spawn_personal_items(self, definition: PersonaDef) -> None:
        """Create the belongings a persona lists.

        A compound entry may name the room the belonging lives in: `bedroom_shirt` is a
        `shirt` in a bedroom. It may lie inside or out: a wallet is as much at home in a drawer.
        """
        known_rooms = set(self._config.room_types) | set(self._config.rooms)
        for entry in definition.persona.personal_items:
            base_type, modifiers = self._config.catalog.split_item(entry)
            room, properties = split_room_prefix(modifiers, known_rooms)
            declaration = Prop(
                key=entry,
                type=base_type,
                properties=tuple(properties),
                rooms=(room,) if room else (),
                inside=None,
                owner=definition.name,
                policy="always_spawn",
                origin=f"persona:{definition.name}:personal_item",
            )
            try:
                self._items.ensure(declaration)
            except (ValueError, SceneGenerationError) as exc:
                log.warning("could not spawn personal item %r for %s: %s", entry, definition.name, exc)

    def _bind_essentials(self, definition: PersonaDef) -> None:
        """Claim for the persona the assets its schedule names, or what it lists as essential."""
        inner = definition.persona
        essentials = [(thing, None) for thing in inner.essentials] or list(dict.fromkeys((block.asset, block.room) for block in inner.schedule))
        for thing_type, room_type in essentials:
            entity = None
            if thing_type == "bed" and inner.shares_bed_with:
                entity = self._find_asset(thing_type, owner=inner.shares_bed_with)
            if entity is None:
                entity = self._find_entity(thing_type, room_type, unowned=True)
            if entity is None and thing_type not in EXCLUSIVE_ASSETS:
                entity = self._find_entity(thing_type, room_type, unowned=False)
            if entity is None and thing_type in self._config.catalog.items:
                entity = self._spawn_essential_item(thing_type, definition.name)
            if entity is None:
                log.warning("could not bind essential %r in room %r for persona %s", thing_type, room_type, definition.name)
                continue
            # Claimed either way: the claim is how a routine finds the sofa its actor
            # reads on, not a statement that nobody else may sit.
            self._state.object(entity.id).claim(definition.name)

    def _find_asset(self, thing_type: str, owner: str) -> Entity | None:
        """The asset of this base type that a named person already claims."""
        catalog = self._config.catalog
        base_type = catalog.split_asset(thing_type)[0]
        assets = self._state.of(ASSET)
        return next((a for a in assets if catalog.split_asset(a.name)[0] == base_type and owner in self._state.object(a.id).owners), None)

    def _find_entity(self, thing_type: str, room_type: str | None, unowned: bool) -> Entity | None:
        """The first asset of this type in the room, else a placed item of the type.

        `unowned` skips anything another persona already claims.
        """
        catalog = self._config.catalog
        base_type = catalog.split_asset(thing_type)[0]
        for asset in self._state.of(ASSET):
            room_id = self._state.object(asset.id).room
            in_room = room_type is None or (room_id is not None and room_type in self._state.room(room_id).names)
            if catalog.split_asset(asset.name)[0] == base_type and in_room and not (unowned and self._state.object(asset.id).owners):
                return asset
        items = (item for item in self._state.of(ITEM) if item.name == thing_type and is_placed(self._state, item.id))
        return next((item for item in items if not (unowned and self._state.object(item.id).owners)), None)

    def _spawn_essential_item(self, item_type: str, persona_name: str) -> Entity | None:
        declaration = Prop(
            key=item_type,
            type=item_type,
            owner=persona_name,
            policy="always_spawn",
            origin=f"persona:{persona_name}:essential",
        )
        try:
            item_ids = self._items.ensure(declaration)
        except (ValueError, SceneGenerationError) as exc:
            log.warning("could not place essential %r for %s: %s", item_type, persona_name, exc)
            return None
        return self._state.entities[item_ids[0]]
