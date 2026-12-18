"""Scene generation: a layout and a furnisher build a configured house into a state."""

from .base import Furnisher, Generator, Layout, SceneGenerationError, draw_assets
from .procedural import ProceduralFurnisher, ProceduralLayout
from .slots import PlacementRules
