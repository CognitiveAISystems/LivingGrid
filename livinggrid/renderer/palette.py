"""The colours the picture is drawn in: MiniGrid's, and a few of the house's own in the same spirit."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass, field

from livinggrid.core.world import Entity

RGB = tuple[int, int, int]
RGBA = tuple[int, int, int, int]

# A colour predicate's name and the colour it is drawn in; grey is lighter than the walls, black lighter than the floor.
COLORS: dict[str, RGB] = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (64, 96, 255),
    "purple": (112, 39, 195),
    "yellow": (255, 255, 0),
    "grey": (160, 160, 160),
    "gray": (160, 160, 160),
    "white": (230, 230, 230),
    "black": (60, 60, 60),
    "pink": (255, 128, 192),
    "brown": (170, 100, 40),
    "tan": (210, 170, 110),
}


@dataclass(frozen=True)
class Palette:
    """Every colour the renderer draws with; `colors` is laid over `COLORS`, so naming one colour changes only it."""

    floor: RGB = (0, 0, 0)
    # Each room's floor, by room index: near-black tints that only tell rooms apart.
    room_floors: tuple[RGB, ...] = ((22, 21, 20), (17, 18, 21), (20, 21, 18), (23, 19, 20))
    wall: RGB = (100, 100, 100)
    grid: RGBA = (255, 255, 255, 14)
    window: RGB = (120, 170, 255)
    colors: dict[str, RGB] = field(default_factory=dict)
    asset: RGB = (160, 160, 160)
    # How much of its saturation and brightness furniture keeps, so agents stay the accent.
    saturation: float = 0.8
    brightness: float = 0.6
    item: RGB = (230, 230, 230)
    agents: tuple[RGB, ...] = ((255, 0, 0), (255, 255, 0), (0, 255, 0), (112, 39, 195))
    # The strongest opacity of the glow round each agent, in its colour; 0 draws none.
    halo: int = 200
    progress: RGB = (255, 255, 255)
    bubble: RGB = (245, 245, 245)
    bubble_text: RGB = (15, 15, 15)
    label: RGB = (165, 165, 165)
    room_label: RGB = (125, 125, 125)
    shadow: RGB = (0, 0, 0)
    zone: RGBA = (255, 255, 255, 36)

    def __post_init__(self) -> None:
        object.__setattr__(self, "colors", COLORS | self.colors)

    def of(self, entity: Entity, fallback: RGB) -> RGB:
        """The colour the entity's first colour predicate names."""
        return next((self.colors[name] for name in entity.predicates if name in self.colors), fallback)

    def muted(self, color: RGB) -> RGB:
        """A colour with less saturation and brightness, for what should not catch the eye."""
        hue, sat, value = colorsys.rgb_to_hsv(*(c / 255 for c in color))
        return tuple(round(255 * c) for c in colorsys.hsv_to_rgb(hue, sat * self.saturation, value * self.brightness))
