"""ConfigLoader — reads the YAML configs into typed models."""

from __future__ import annotations

import warnings
from pathlib import Path

import yaml

from .definitions import AssetDef, Catalog, Inventory, ItemDef, PartDef, split_compound
from .scene import HouseDef, PersonaDef, RoomDef, SceneConfig, SceneDef


class ConfigLoader:
    """Load scene configuration and catalogs."""

    def __init__(self, configs_dir: str | Path) -> None:
        self._dir = Path(configs_dir)
        self._catalog_dir = self._dir / "catalog"
        self._personas_dir = self._catalog_dir / "personas"
        self._catalog: Catalog | None = None
        self._room_types: dict[str, RoomDef] | None = None

    @staticmethod
    def _read(path: Path) -> dict:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _read_dir(self, name: str, model: type) -> dict[str, object]:
        """The definitions of a catalog directory, merged across its files; a later one overrides an earlier one of the same name."""
        out: dict[str, object] = {}
        for yaml_file in sorted((self._catalog_dir / name).glob("*.yaml")):
            for entry, body in self._read(yaml_file).items():
                if not isinstance(body, dict):
                    continue
                if entry in out:
                    warnings.warn(f"Duplicate catalog entry '{entry}' in {yaml_file.name} overrides earlier definition", stacklevel=3)
                out[entry] = model(**body)
        return out

    def load_catalog(self) -> Catalog:
        if self._catalog is None:
            parts_path = self._catalog_dir / "parts.yaml"
            parts = {name: PartDef(**data) for name, data in self._read(parts_path).items() if isinstance(data, dict)} if parts_path.exists() else {}
            inventory_path = self._catalog_dir / "inventory.yaml"
            inventory = Inventory(**self._read(inventory_path)) if inventory_path.exists() else Inventory()
            self._catalog = Catalog(assets=self._read_dir("assets", AssetDef), items=self._read_dir("items", ItemDef), parts=parts, inventory=inventory)
        return self._catalog

    def load_room_types(self) -> dict[str, RoomDef]:
        """Room definitions by room type."""
        if self._room_types is None:
            rooms = [RoomDef(**self._read(path)) for path in sorted((self._catalog_dir / "rooms").glob("*.yaml"))]
            self._room_types = {room.room_type: room for room in rooms}
        return self._room_types

    def load_room(self, name: str) -> RoomDef:
        """The definition of a compound room type, its variants applied."""
        room_types = self.load_room_types()
        base, modifiers = split_compound(name, set(room_types))
        return room_types[base].with_variants(modifiers)

    def load_house(self, name: str) -> HouseDef:
        return HouseDef(**self._read(self._dir / "houses" / f"{name}.yaml"))

    def _persona_path(self, name: str) -> Path | None:
        """Find a persona file in any personas subdirectory (home, office, …)."""
        matches = sorted(self._personas_dir.rglob(f"{name}.yaml"))
        if len(matches) > 1:
            warnings.warn(f"Persona '{name}' defined in several files: {[str(p) for p in matches]}; using {matches[0]}", stacklevel=3)
        return matches[0] if matches else None

    def load_persona(self, name: str) -> PersonaDef:
        path = self._persona_path(name)
        if path is None:
            raise FileNotFoundError(f"Persona '{name}' not found in {self._personas_dir}")
        return PersonaDef(**self._read(path))

    def load_scene(self, name: str) -> SceneConfig:
        scene = SceneDef(name=name, **self._read(self._dir / "scenes" / f"{name}.yaml"))
        house = self.load_house(scene.house)
        room_types = self.load_room_types()
        rooms: dict[str, RoomDef] = {}
        for ref in house.rooms:
            try:
                rooms[ref.name] = self.load_room(ref.type)
            except KeyError:
                warnings.warn(f"Room type '{ref.type}' for instance '{ref.name}' not found among known room types: {sorted(room_types)}", stacklevel=2)
        paths = {agent.name: self._persona_path(agent.name) for agent in scene.agents}
        return SceneConfig(
            scene=scene,
            house=house,
            rooms=rooms,
            room_types=set(room_types) | {f"{variant}_{name}" for name, room in room_types.items() for variant in room.variants},
            personas={name: PersonaDef(**self._read(path)) for name, path in paths.items() if path is not None},
            catalog=self.load_catalog(),
        )
