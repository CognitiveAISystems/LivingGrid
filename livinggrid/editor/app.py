"""The editor window: paint a scene's rooms, cut doorways in their walls and stand catalog furniture, then save the drawn house."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from random import Random

import pygame

from livinggrid.core.space import Cell
from livinggrid.generation import Generator
from livinggrid.generation.check import unreachable_assets
from livinggrid.generation.procedural.placement.floor import asset_wall_span
from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.objects import WALL_MOUNTED
from livinggrid.household.model.places import START
from livinggrid.renderer import Renderer, fit_tile
from livinggrid.renderer.inspector import cell_at, cell_lines, draw_tooltip

from .drawn import DrawnHouse

WIDTH = 1360
HEIGHT = 880
PANEL = 380
ROWS = 24
MODES = ("rooms", "doors", "furniture")
HELP = {
    "rooms": ["drag LMB: paint the room", "drag RMB: erase floor", "up/down, wheel: pick a room"],
    "doors": ["LMB on a wall: add or remove a doorway cell", "T: door or open span"],
    "furniture": ["type: filter, backspace: undo a letter", "up/down, wheel: pick a type", "space: rotate", "LMB: place, RMB: remove"],
}
COMMON = ["1 2 3: rooms, doors, furniture", "enter: check reachability", "ctrl+z: undo, ctrl+s: save"]
TEXT = (235, 235, 235)
MUTED = (140, 140, 140)
ACCENT = (229, 57, 53)
GOOD = (80, 200, 120)
PANEL_BG = (20, 20, 20)


class Editor:
    """A drawn house under edit, rebuilt and redrawn after each change."""

    def __init__(self, config: SceneConfig, house: DrawnHouse, path: Path) -> None:
        self.config = config
        self.house = house
        self.path = path
        self.renderer = Renderer()
        self.titles = sorted(config.rooms)
        self.types = sorted(name for name in config.catalog.assets if name != "door")
        self.mode = "rooms"
        self.room = 0
        self.choice = 0
        self.filter = ""
        self.facing = 1
        self.drag: tuple[int, Cell] | None = None
        self.history: list[DrawnHouse] = []
        self.unreachable: list[int] = []
        self.message = f"editing {path}"
        self.state = self._stand()
        self.tile = fit_tile(self.state, WIDTH - PANEL, HEIGHT)

    def _stand(self):
        """The house as drawn so far: its painted rooms, doors and furniture."""
        config = self.config.model_copy(update={"rooms": {title: room for title, room in self.config.rooms.items() if self.house.rooms.get(title)}})
        return Generator(self.house, self.house).stand(config, {}, Random(0), START)

    def edit(self, change: Callable[[], None]) -> None:
        """Apply a change and redraw; a change the house cannot be built with is taken back."""
        before = copy.deepcopy(self.house)
        change()
        if self.house == before:
            return
        try:
            self.state = self._stand()
        except Exception as error:
            self.house = before
            self.message = f"refused: {error}"
            return
        self.history.append(before)
        self.unreachable = []

    # --- rooms

    def paint(self, cells: set[Cell], title: str) -> None:
        """Make cells the room's floor, keeping a wall cell between it and every other room and round the grid."""
        others = {cell for other, floor in self.house.rooms.items() if other != title for cell in floor}
        floor = self.house.rooms.setdefault(title, set())
        for x, y in cells:
            inside = 0 < x < self.house.width - 1 and 0 < y < self.house.height - 1
            if inside and not any((x + dx, y + dy) in others for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                floor.add((x, y))
                self.house.doorways.pop((x, y), None)

    def erase(self, cells: set[Cell]) -> None:
        """Take cells out of every room's floor, and drop the doorways left with no floor beside them."""
        for floor in self.house.rooms.values():
            floor -= cells
        floors = {cell for floor in self.house.rooms.values() for cell in floor}
        self.house.doorways = {cell: door for cell, door in self.house.doorways.items() if any(side in floors for side in _sides(cell))}

    # --- doors

    def toggle_doorway(self, cell: Cell) -> None:
        """Open a doorway cell in a wall beside some floor, joining the doorway next to it; or close it again."""
        if cell in self.house.doorways:
            del self.house.doorways[cell]
            return
        if cell not in self.state.space.walls() or not any(self.state.space.room(side) is not None for side in _sides(cell)):
            return
        self.house.doorways[cell] = next((self.house.doorways[side] for side in _sides(cell) if side in self.house.doorways), True)

    def toggle_door(self, cell: Cell) -> None:
        """Hang a door in the doorway on a cell, or take it down for an open span."""
        for cells, door in self.house.doorway_groups():
            if cell in cells:
                self.house.doorways.update(dict.fromkeys(cells, not door))

    # --- furniture

    def options(self) -> list[str]:
        """The asset types the filter matches; a compound name the catalog resolves comes first."""
        matches = [name for name in self.types if self.filter in name]
        if self.filter and self.filter not in self.types:
            try:
                self.config.catalog.asset(self.filter)
                matches.insert(0, self.filter)
            except KeyError:
                pass
        return matches

    def footprint(self, asset_type: str, anchor: Cell) -> frozenset[Cell]:
        """The cells an asset covers from its top-left cell, its wall side along its back, as the generator stands it."""
        spec = self.config.catalog.asset(asset_type)
        along = asset_wall_span(spec)
        depth = spec.width + spec.height - along
        w, h = (along, depth) if self.facing in (1, 3) else (depth, along)
        return frozenset((anchor[0] + dx, anchor[1] + dy) for dx in range(w) for dy in range(h))

    def fits(self, asset_type: str, cells: frozenset[Cell]) -> bool:
        """Whether the cells are open floor or ground, clear of walls, doorways and any piece of the same kind."""
        passable = self.config.catalog.asset(asset_type).passable
        grid = self.state.space
        if any(not (0 <= x < grid.width and 0 <= y < grid.height) for x, y in cells):
            return False
        if cells & grid.walls() or any(cell in self.house.doorways for cell in cells):
            return False
        return not any(cells & taken and self.config.catalog.asset(other).passable == passable for other, _, taken, _, _ in self.house.assets)

    def place(self, asset_type: str, anchor: Cell) -> None:
        """Stand an asset; one that lets agents by hangs on the wall unless it stands beside a host."""
        cells = self.footprint(asset_type, anchor)
        if not self.fits(asset_type, cells):
            self.message = f"{asset_type} does not fit there"
            return
        spec = self.config.catalog.asset(asset_type)
        hangs = spec.passable and (not spec.host_types or spec.host_placement == "over")
        self.house.assets.append((asset_type, anchor, cells, self.facing, (str(WALL_MOUNTED),) if hangs else ()))

    def remove(self, cell: Cell) -> None:
        """Take away the piece last placed over a cell."""
        hits = [index for index, asset in enumerate(self.house.assets) if cell in asset[2]]
        if hits:
            del self.house.assets[hits[-1]]

    def check(self) -> None:
        """Report unpainted rooms, a missing entrance and the furniture nobody can reach from the front door."""
        missing = [title for title in self.titles if not self.house.rooms.get(title)]
        if missing:
            self.message = f"unpainted rooms: {', '.join(missing)}"
        elif not any(len(doorway.rooms) == 1 for doorway in self.state.space.doorways()):
            self.message = "no entrance: cut a doorway to the outdoors"
        else:
            self.unreachable = unreachable_assets(self.state)
            names = sorted({self.state.entities[asset].name for asset in self.unreachable})
            self.message = f"unreachable: {', '.join(names)}" if names else "every piece is reachable"

    # --- input

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            self._key(event)
        elif event.type == pygame.MOUSEWHEEL:
            self._scroll(-event.y)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
            cell = self._cell(event.pos)
            if cell is not None:
                self.drag = (event.button, cell)
        elif event.type == pygame.MOUSEBUTTONUP and self.drag is not None:
            button, start = self.drag
            self.drag = None
            cell = self._cell(event.pos)
            if cell is not None:
                self._click(button, start, cell)

    def _key(self, event: pygame.event.Event) -> None:
        ctrl = event.mod & pygame.KMOD_CTRL
        if ctrl and event.key == pygame.K_s:
            self.house.save(self.path)
            self.message = f"saved {self.path}"
        elif ctrl and event.key == pygame.K_z and self.history:
            self.house = self.history.pop()
            self.state = self._stand()
        elif event.unicode in ("1", "2", "3"):
            self.mode = MODES[int(event.unicode) - 1]
        elif event.key in (pygame.K_UP, pygame.K_DOWN):
            self._scroll(1 if event.key == pygame.K_DOWN else -1)
        elif event.key == pygame.K_RETURN:
            self.check()
        elif self.mode == "doors" and event.key == pygame.K_t:
            cell = self._cell(pygame.mouse.get_pos())
            if cell is not None:
                self.edit(lambda: self.toggle_door(cell))
        elif self.mode == "furniture" and event.key == pygame.K_SPACE:
            self.facing = (self.facing + 1) % 4
        elif self.mode == "furniture" and event.key == pygame.K_BACKSPACE:
            self.filter, self.choice = self.filter[:-1], 0
        elif self.mode == "furniture" and event.unicode and (event.unicode.isalpha() or event.unicode in "-_"):
            self.filter, self.choice = self.filter + event.unicode.lower(), 0

    def _scroll(self, step: int) -> None:
        if self.mode == "rooms":
            self.room = (self.room + step) % len(self.titles)
        elif self.mode == "furniture" and self.options():
            self.choice = (self.choice + step) % len(self.options())

    def _click(self, button: int, start: Cell, end: Cell) -> None:
        if self.mode == "rooms":
            cells = _rect(start, end)
            self.edit(lambda: self.paint(cells, self.titles[self.room]) if button == 1 else self.erase(cells))
        elif self.mode == "doors" and button == 1:
            self.edit(lambda: self.toggle_doorway(end))
        elif self.mode == "furniture" and button == 3:
            self.edit(lambda: self.remove(end))
        elif self.mode == "furniture" and self.options():
            self.edit(lambda: self.place(self.options()[self.choice], end))

    def _cell(self, pixel: tuple[int, int]) -> Cell | None:
        return cell_at(pixel, (0, 0), self.tile, self.state.space) if pixel[0] < WIDTH - PANEL else None

    # --- drawing

    def draw(self, screen: pygame.Surface, font: pygame.font.Font) -> None:
        screen.fill(PANEL_BG)
        screen.blit(self.renderer.render(self.state, self.tile), (0, 0))
        hover = self._cell(pygame.mouse.get_pos())
        for asset in self.unreachable:
            for cell in self.state.space.locations(asset):
                self._outline(screen, {cell}, ACCENT)
        if hover is not None and self.drag is not None and self.mode == "rooms":
            self._outline(screen, _rect(self.drag[1], hover), TEXT)
        elif hover is not None and self.mode == "furniture" and self.options():
            asset_type = self.options()[self.choice]
            cells = self.footprint(asset_type, hover)
            self._outline(screen, cells, GOOD if self.fits(asset_type, cells) else ACCENT)
        elif hover is not None:
            self._outline(screen, {hover}, TEXT)
        self._panel(screen, font)
        if hover is not None and self.mode != "furniture":
            draw_tooltip(screen, font, cell_lines(self.state, hover, lambda entity: self.state.entities[entity].name), pygame.mouse.get_pos())

    def _outline(self, screen: pygame.Surface, cells: set[Cell], color: tuple[int, int, int]) -> None:
        for x, y in cells:
            pygame.draw.rect(screen, color, (x * self.tile, y * self.tile, self.tile, self.tile), 1)

    def _panel(self, screen: pygame.Surface, font: pygame.font.Font) -> None:
        lines: list[tuple[str, tuple[int, int, int]]] = [("   ".join(f"[{mode}]" if mode == self.mode else mode for mode in MODES), TEXT), ("", MUTED)]
        if self.mode == "rooms":
            lines += [(f"{'>' if index == self.room else ' '} {title}{'' if self.house.rooms.get(title) else '  (unpainted)'}", TEXT if index == self.room else MUTED) for index, title in enumerate(self.titles)]
        elif self.mode == "furniture":
            options = self.options()
            first = max(0, min(self.choice - ROWS // 2, len(options) - ROWS))
            lines += [(f"filter: {self.filter}_   facing: {'right down left up'.split()[self.facing]}", TEXT)]
            lines += [(f"{'>' if index == self.choice else ' '} {name}", TEXT if index == self.choice else MUTED) for index, name in enumerate(options[first : first + ROWS], first)]
        lines += [("", MUTED)] + [(text, MUTED) for text in HELP[self.mode] + COMMON] + [("", MUTED)]
        lines += [(self.message[start : start + 48], ACCENT) for start in range(0, len(self.message), 48)]
        for row, (text, color) in enumerate(lines):
            screen.blit(font.render(text, True, color), (WIDTH - PANEL + 12, 12 + row * font.get_linesize()))


def _sides(cell: Cell) -> list[Cell]:
    x, y = cell
    return [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]


def _rect(a: Cell, b: Cell) -> set[Cell]:
    return {(x, y) for x in range(min(a[0], b[0]), max(a[0], b[0]) + 1) for y in range(min(a[1], b[1]), max(a[1], b[1]) + 1)}


def run(config: SceneConfig, house: DrawnHouse, path: Path) -> None:
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption(f"LivingGrid editor: {path.name}")
    font = pygame.font.Font(None, 22)
    editor = Editor(config, house, path)
    clock = pygame.time.Clock()
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            editor.handle(event)
        editor.draw(screen, font)
        pygame.display.flip()
        clock.tick(60)
