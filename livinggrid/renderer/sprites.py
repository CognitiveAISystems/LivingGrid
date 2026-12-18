"""Pixel-art furniture: grey shade maps tinted to an asset's colour and turned the way the asset faces.

A sprite is drawn front down at six pixels to a cell of its footprint: `chair.png`. Its shade 128 is the asset's own
colour; darker shades go toward black and lighter ones toward white. A facing may have its own drawing, named by the
direction the front looks, `chair.left.png` (right, down, left or up), drawn over the footprint as it lies that way;
a facing without one turns the front-down sprite.
"""

from __future__ import annotations

from pathlib import Path

import pygame

from livinggrid.renderer.palette import RGB

SPRITES = Path(__file__).parent / "sprites"
# Facings in the order space numbers them.
_DIRECTIONS = ("right", "down", "left", "up")


class Sprites:
    """The sprites on disk, loaded once and tinted once per colour."""

    def __init__(self) -> None:
        self._shades: dict[tuple[str, int], pygame.Surface | None] = {}
        self._tinted: dict[tuple[str, int, RGB], pygame.Surface | None] = {}

    def picture(self, name: str, type_: str, color: RGB, facing: int, area: pygame.Rect) -> pygame.Surface | None:
        """The asset's sprite in its colour, turned to its facing, blown up over `area`; None when its type has none."""
        key = (name, facing, color)
        if key not in self._tinted:
            shades = self._shade_map(name, type_, facing)
            self._tinted[key] = None if shades is None else _tint(shades, color)
        sprite = self._tinted[key]
        return None if sprite is None else pygame.transform.scale(sprite, area.size)

    def _shade_map(self, name: str, type_: str, facing: int) -> pygame.Surface | None:
        """The map drawn for this very name, else for its type, else for the type its last word names (`lounge_chair` takes
        `chair`); for each, the drawing of this facing first, else the front-down one turned."""
        if (name, facing) not in self._shades:
            self._shades[name, facing] = None
            for key in (name, type_, type_.rsplit("_", 1)[-1]):
                drawn, front_down = SPRITES / f"{key}.{_DIRECTIONS[facing]}.png", SPRITES / f"{key}.png"
                if drawn.exists():
                    self._shades[name, facing] = pygame.image.load(drawn)
                    break
                if front_down.exists():
                    self._shades[name, facing] = pygame.transform.rotate(pygame.image.load(front_down), (1 - facing) % 4 * 90)
                    break
        return self._shades[name, facing]


def _tint(shades: pygame.Surface, color: RGB) -> pygame.Surface:
    out = pygame.Surface(shades.get_size(), pygame.SRCALPHA)
    for x in range(shades.get_width()):
        for y in range(shades.get_height()):
            shade, _, _, alpha = shades.get_at((x, y))
            if shade < 128:
                rgb = tuple(c * shade // 128 for c in color)
            else:
                rgb = tuple(c + (255 - c) * (shade - 128) // 127 for c in color)
            out.set_at((x, y), (*rgb, alpha))
    return out
