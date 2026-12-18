"""The hover inspector: the grid cell under a cursor and a boxed list of what stands and lies on it."""

from __future__ import annotations

import pygame

from livinggrid.renderer.layout import Line, cell_lines
from livinggrid.renderer.palette import RGB, RGBA

BACKGROUND: RGBA = (14, 14, 14, 235)
BORDER: RGB = (229, 57, 53)
TEXT: RGB = (235, 235, 235)
MUTED: RGB = (140, 140, 140)
INDENT = 14
PAD = 6
CURSOR_OFFSET = 14

def cell_at(pixel: tuple[int, int], origin: tuple[int, int], tile: int, grid) -> tuple[int, int] | None:
    """The grid cell under a pixel, given where the picture was blitted."""
    x, y = (pixel[0] - origin[0]) // tile, (pixel[1] - origin[1]) // tile
    return (x, y) if 0 <= x < grid.width and 0 <= y < grid.height else None


def draw_tooltip(surface: pygame.Surface, font: pygame.font.Font, lines: list[Line], cursor: tuple[int, int], within: pygame.Rect | None = None) -> None:
    """`lines` boxed beside `cursor`, flipped to its other side where they would leave `within` (the whole surface by default)."""
    if not lines:
        return
    within = within or surface.get_rect()
    colors = {"name": TEXT, "meta": MUTED}
    rendered = [(indent, font.render(text, True, colors[style])) for indent, text, style in lines]
    line_h = font.get_linesize()
    width = max(r.get_width() + indent * INDENT for indent, r in rendered) + 2 * PAD
    height = line_h * len(rendered) + 2 * PAD

    mx, my = cursor
    tx, ty = mx + CURSOR_OFFSET, my + CURSOR_OFFSET
    if tx + width > within.right:
        tx = max(within.left, mx - CURSOR_OFFSET - width)
    if ty + height > within.bottom:
        ty = max(within.top, my - CURSOR_OFFSET - height)

    box = pygame.Surface((width, height), pygame.SRCALPHA)
    box.fill(BACKGROUND)
    pygame.draw.rect(box, BORDER, box.get_rect(), 1)
    for i, (indent, text) in enumerate(rendered):
        box.blit(text, (PAD + indent * INDENT, PAD + i * line_h))
    surface.blit(box, (tx, ty))
