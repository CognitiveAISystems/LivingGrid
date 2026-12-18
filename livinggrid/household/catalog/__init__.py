"""The household catalog: what types of rooms, assets and items exist, and scenes built from them."""

from pathlib import Path

from .definitions import AssetDef, Catalog, DemandSpec, ItemDef, PartSpec, split_compound
from .loader import ConfigLoader
from .scene import PersonaDef, PersonaInner, Presence, RoomDef, SceneConfig, split_room_prefix

CONFIGS = Path(__file__).resolve().parent.parent / "configs"


def load_scene(scene: str) -> SceneConfig:
    """The configuration of a named scene shipped with the package."""
    return ConfigLoader(CONFIGS).load_scene(scene)
