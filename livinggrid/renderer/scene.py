"""A pygame picture of the scene: floors, walls, assets, items, agents and what they are doing."""

from __future__ import annotations

import math
from collections.abc import Iterable

import pygame

from livinggrid.core.space import STEPS
from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT
from livinggrid.household.model.graph import AGENT, ASSET
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import PASSAGE, WALL_MOUNTED, Object
from livinggrid.household.transitions import household_transitions
from livinggrid.renderer.layout import doing, piles, solid
from livinggrid.renderer.palette import RGB, Palette
from livinggrid.renderer.sprites import Sprites

_LABEL_MIN_SIZE = 13
# Asset names smaller than this are left out: the tile is too small to read them.
_ASSET_LABEL_MIN_SIZE = 11
# Where an asset label may sit, in label widths/heights away from its spot.
_LABEL_CANDIDATE_OFFSETS = ((0, 0), (0, -1), (0, 1), (-1, 0), (1, 0), (0, -2), (0, 2))
_ARROW = ((0.12, 0.17), (0.90, 0.50), (0.12, 0.83), (0.30, 0.50))
# Below these tiles the grid lines, item counts and speech text would only add noise.
_GRID_MIN_TILE = 8
_ROOM_LABEL_MIN_TILE = 5
# Agents are drawn at least this many pixels across, so they stay the accent on a zoomed-out house.
_AGENT_MIN_SIZE = 18
_NAME_MIN_TILE = 16
_COUNT_MIN_TILE = 14
_SPEECH_MIN_TILE = 10


def fit_tile(state: HouseWorld, width: int, height: int) -> int:
    """The biggest tile, in pixels, at which the whole grid fits a box of this size."""
    return max(1, min(width // state.space.width, height // state.space.height))


class Renderer:
    """Draws a state onto a pygame Surface in a palette's colours."""

    def __init__(self, palette: Palette | None = None):
        self.palette = palette or Palette()
        self._sprites = Sprites()
        self._fonts: dict[int, pygame.font.Font] = {}
        # The static layers per tile, with the door state they were drawn for.
        self._backgrounds: dict[int, tuple[tuple, pygame.Surface]] = {}
        # Each agent's glow by radius and colour, and its arrow by size, colour and facing.
        self._glows: dict[tuple[int, RGB], pygame.Surface] = {}
        self._arrows: dict[tuple, pygame.Surface] = {}
        self._transitions = {transition.name: transition for transition in household_transitions()}

    def render(self, state: HouseWorld, tile: int = 32, view: pygame.Rect | None = None, zones: Iterable[int] = (), speech: dict[int, str] | None = None,
               activities: dict[int, str] | None = None) -> pygame.Surface:
        """The scene at `tile` pixels a cell, cut to `view` (pixels of the whole picture); the reach of each agent in `zones`
        shaded, what each agent in `speech` says over its head, and under its name its activity from `activities` and its action."""
        background = self._background(state, tile)
        view = background.get_rect() if view is None else view.clip(background.get_rect())
        surf = background.subsurface(view).copy()
        origin = view.topleft
        self._draw_interaction_zones(surf, state, tile, origin, zones)
        self._draw_items(surf, state, tile, origin)
        self._draw_agents(surf, state, tile, origin, activities or {})
        for agent_id, text in (speech or {}).items():
            if PRESENT.has(state.entities[agent_id]):
                self._draw_bubble(surf, text, _cell_rect(state.space.pose(agent_id).location, tile, origin), tile)
        return surf

    def _background(self, state: HouseWorld, ts: int) -> pygame.Surface:
        """The static layers: floors, grid, walls, assets and labels, redrawn when a door moves."""
        grid = state.space
        key = (id(grid), tuple((asset.id, state.object(asset.id).is_open) for asset in state.of(ASSET)))
        if ts in self._backgrounds and self._backgrounds[ts][0] == key:
            return self._backgrounds[ts][1]

        surf = pygame.Surface((grid.width * ts, grid.height * ts))
        surf.fill(self.palette.floor)
        tints = self.palette.room_floors
        tint = {room.id: tints[index % len(tints)] for index, room in enumerate(state.house.rooms)}
        floors = [(tint[room.id], room.cells) for room in state.house.rooms]
        floors += [(tint[min(doorway.rooms)], doorway.cells) for doorway in state.house.doorways]
        for color, cells in floors:
            for x, y in cells:
                surf.fill(color, (x * ts, y * ts, ts, ts))
        if ts >= _GRID_MIN_TILE:
            self._draw_grid(surf, ts)
        walls = set(grid.walls())
        for x, y in walls:
            surf.fill(self.palette.wall, (x * ts, y * ts, ts, ts))
        self._draw_assets(surf, state, ts, walls)
        self._draw_asset_labels(surf, state, ts, self._draw_room_labels(surf, state, ts))

        self._backgrounds[ts] = (key, surf)
        return surf

    # Layers

    def _draw_grid(self, surf: pygame.Surface, ts: int) -> None:
        """MiniGrid's cell lines, faint over the floor."""
        line = max(1, round(0.031 * ts))
        column = pygame.Surface((line, surf.get_height()), pygame.SRCALPHA)
        column.fill(self.palette.grid)
        row = pygame.Surface((surf.get_width(), line), pygame.SRCALPHA)
        row.fill(self.palette.grid)
        for x in range(0, surf.get_width(), ts):
            surf.blit(column, (x, 0))
        for y in range(0, surf.get_height(), ts):
            surf.blit(row, (0, y))

    def _draw_assets(self, surf: pygame.Surface, state: HouseWorld, ts: int, walls: set) -> None:
        """Solid assets first, then what an agent walks over, doors and wall-hung objects."""
        space = state.space
        standing = solid(state)
        for asset in sorted(state.of(ASSET), key=lambda asset: asset.id not in standing):
            cells = space.locations(asset.id)
            if not cells:
                continue
            color = self.palette.of(asset, self.palette.asset)
            if PASSAGE.has(asset):
                # Doors keep their full colour: they must read against the wall.
                self._draw_door(surf, cells, ts, asset.id in standing, walls, color)
            elif WALL_MOUNTED.has(asset):
                self._draw_hanging(surf, state, asset, cells, ts)
            else:
                self._draw_piece(surf, state, asset, cells, ts, self.palette.muted(color), 0.08 if asset.id in standing else 0.24)

    def _draw_piece(self, surf: pygame.Surface, state: HouseWorld, asset: Entity, cells, ts: int, color: RGB, inset: float) -> None:
        """The asset's sprite over its whole footprint; an outlined box in its colour when its type has none."""
        area = _floor_rect(cells, ts)
        picture = self._sprites.picture(asset.name, Object(state, asset.id).type, color, state.space.pose(asset.id).facing, area)
        if picture is not None:
            surf.blit(picture, area)
            return
        box = area.inflate(-2 * round(inset * ts), -2 * round(inset * ts))
        if box.width > 0 and box.height > 0:
            pygame.draw.rect(surf, color, box, max(2, ts // 10))

    def _draw_door(self, surf: pygame.Surface, cells, ts: int, closed: bool, walls: set, color: RGB) -> None:
        """MiniGrid's door over the whole opening: closed, a framed panel with a light handle; open, the leaf swung to one end."""
        area = _floor_rect(cells, ts)
        x, y = min(cells)
        # Whether the wall the door stands in runs left to right.
        across = area.width > area.height or (area.width == area.height and ((x - 1, y) in walls or (x + 1, y) in walls))
        if closed:
            surf.fill(color, area)
            surf.fill(tuple(round(0.7 * c) for c in color), area.inflate(-round(0.2 * ts), -round(0.2 * ts)))
            handle = (area.right - round(0.25 * ts), area.centery) if across else (area.centerx, area.bottom - round(0.25 * ts))
            pygame.draw.circle(surf, tuple((c + 255) // 2 for c in color), handle, max(1, round(0.1 * ts)))
            return
        leaf = round(0.12 * ts)
        surf.fill(color, (area.left, area.top, leaf, area.height) if across else (area.left, area.top, area.width, leaf))

    def _draw_hanging(self, surf: pygame.Surface, state: HouseWorld, asset: Entity, cells, ts: int) -> None:
        """Along the footprint's back, where the wall is: a window as a thin pane, anything else as a shallow cabinet with a door a cell."""
        window = Object(state, asset.id).type == "window"
        color = self.palette.muted(self.palette.window if window else self.palette.of(asset, self.palette.asset))
        thick = max(2, ts // 5) if window else max(3, round(0.45 * ts))
        dx, dy = STEPS[(state.space.pose(asset.id).facing + 2) % 4]
        area = _floor_rect(cells, ts)
        bar = {
            (1, 0): (area.right - thick, area.top, thick, area.height),
            (-1, 0): (area.left, area.top, thick, area.height),
            (0, 1): (area.left, area.bottom - thick, area.width, thick),
            (0, -1): (area.left, area.top, area.width, thick),
        }[(dx, dy)]
        rect = pygame.Rect(bar).inflate(-2, 0) if dx == 0 else pygame.Rect(bar).inflate(0, -2)
        if window:
            pygame.draw.rect(surf, color, rect, border_radius=thick // 2)
            return
        edge = tuple(c // 2 for c in color)
        pygame.draw.rect(surf, color, rect)
        pygame.draw.rect(surf, edge, rect, 1)
        for split in range(ts, max(rect.width, rect.height), ts):
            if dx == 0:
                pygame.draw.line(surf, edge, (rect.left + split, rect.top), (rect.left + split, rect.bottom - 1))
            else:
                pygame.draw.line(surf, edge, (rect.left, rect.top + split), (rect.right - 1, rect.top + split))

    def _draw_room_labels(self, surf: pygame.Surface, state: HouseWorld, ts: int) -> list[pygame.Rect]:
        """Name every room in the first of its corners where the name lies on bare floor and meets no other; returns what the names took."""
        taken: list[pygame.Rect] = []
        if ts < _ROOM_LABEL_MIN_TILE:
            return taken
        font = self._font(max(_LABEL_MIN_SIZE, int(ts * 0.55)))
        furnished = {cell for asset in state.of(ASSET) for cell in state.space.locations(asset.id)}
        for room in state.house.rooms:
            cells = room.cells
            area = _floor_rect(cells, ts).inflate(-ts // 2, -ts // 2)
            name = room.entity.name.upper()
            for corner in ("topleft", "topright", "bottomleft", "bottomright"):
                rect = pygame.Rect((0, 0), font.size(name))
                setattr(rect, corner, getattr(area, corner))
                covered = {(x, y) for x in range(rect.left // ts, (rect.right - 1) // ts + 1) for y in range(rect.top // ts, (rect.bottom - 1) // ts + 1)}
                if covered <= cells and covered.isdisjoint(furnished) and rect.collidelist(taken) == -1:
                    self._blit_label(surf, name, font, rect, self.palette.room_label)
                    taken.append(rect)
                    break
        return taken

    def _draw_asset_labels(self, surf: pygame.Surface, state: HouseWorld, ts: int, taken: list[pygame.Rect]) -> None:
        """Name every asset in its middle where the tile is big enough to read; a name never covers another."""
        size = int(ts * 0.45)
        if size < _ASSET_LABEL_MIN_SIZE:
            return
        font = self._font(size)
        bounds = surf.get_rect()
        assets = [asset for asset in state.of(ASSET) if not PASSAGE.has(asset)]
        for asset in sorted(assets, key=lambda asset: len(state.space.locations(asset.id)), reverse=True):
            cells = state.space.locations(asset.id)
            if not cells:
                continue
            box = _floor_rect(cells, ts)
            text = asset.name.replace("_", " ")
            width, height = font.size(text)
            rect = pygame.Rect(int(box.centerx - width / 2), int(box.centery - height / 2), width, height)
            for dx, dy in _LABEL_CANDIDATE_OFFSETS:
                spot = rect.move(dx * rect.width, dy * rect.height)
                if bounds.contains(spot) and spot.collidelist(taken) == -1:
                    self._blit_label(surf, text, font, spot, self.palette.label)
                    taken.append(spot)
                    break

    def _draw_items(self, surf: pygame.Surface, state: HouseWorld, ts: int, origin: tuple[int, int]) -> None:
        """A MiniGrid ball per cell for the items lying open there, those on an asset spread over its footprint; a pile shows its count."""
        radius = max(1, round(0.16 * ts))
        for cell, items in piles(state).items():
            center = _cell_rect(cell, ts, origin).center
            pygame.draw.circle(surf, self.palette.shadow, center, radius + 1)
            pygame.draw.circle(surf, self.palette.muted(self.palette.of(items[0], self.palette.item)), center, radius)
            if len(items) > 1 and ts >= _COUNT_MIN_TILE:
                font = self._font(int(0.45 * ts))
                text = str(len(items))
                self._blit_label(surf, text, font, pygame.Rect((center[0] + radius, center[1] - radius), font.size(text)), self.palette.label)

    def _draw_agents(self, surf: pygame.Surface, state: HouseWorld, ts: int, origin: tuple[int, int], activities: dict[int, str]) -> None:
        """A soft glow in its colour, an arrow pointing where it faces, its name and what it does, what it holds at its tip, and how far its work has come."""
        colors = self.palette.agents
        grow = max(0, _AGENT_MIN_SIZE - ts)
        agents = [(agent, colors[index % len(colors)]) for index, agent in enumerate(state.of(AGENT)) if PRESENT.has(agent)]
        bodies = {agent.id: _cell_rect(state.space.pose(agent.id).location, ts, origin).inflate(grow, grow) for agent, _ in agents}
        if self.palette.halo:
            # Wide enough to find the agent on a zoomed-out house, a cell and a half close up.
            radius = round(max(1.5 * ts, 2.2 * _AGENT_MIN_SIZE))
            for agent, color in agents:
                x, y = bodies[agent.id].center
                surf.blit(self._glow(radius, color), (x - radius, y - radius))
        # Where names already stand: a name that meets one moves above its agent, or is left out.
        names: list[pygame.Rect] = []
        for agent, color in agents:
            body = bodies[agent.id]
            facing = state.space.pose(agent.id).facing
            surf.blit(self._arrow(body.width, color, facing), body)
            if ts >= _NAME_MIN_TILE:
                spot = self._draw_tag(surf, agent.name, body, int(0.55 * ts), names)
                label = " · ".join(part for part in (activities.get(agent.id), doing(state, agent.id)) if part)
                if spot is not None and label:
                    self._draw_tag(surf, label, spot, int(0.5 * ts), names)
            held = state.agent(agent.id).hand_item
            if held is not None:
                tip = _rotate((body.x + _ARROW[1][0] * body.width, body.y + _ARROW[1][1] * body.height), body.center, facing * math.pi / 2)
                pygame.draw.circle(surf, self.palette.shadow, tip, max(1, round(0.14 * ts)) + 1)
                pygame.draw.circle(surf, self.palette.of(held, self.palette.item), tip, max(1, round(0.14 * ts)))
            self._draw_progress(surf, state, agent.id, body, ts)

    def _draw_tag(self, surf: pygame.Surface, words: str, body: pygame.Rect, size: int, names: list[pygame.Rect]) -> pygame.Rect | None:
        """Words on a light rounded tag under `body`, or above it when that spot is taken; left out when both are."""
        font = self._font(size)
        text = font.render(words, True, self.palette.bubble_text)
        pad = text.get_height() // 2
        tag = pygame.Rect(0, 0, text.get_width() + 2 * pad, text.get_height() + pad // 2)
        below = tag.move(body.centerx - tag.width // 2, body.bottom + 1)
        spot = next((rect for rect in (below, below.move(0, -body.height - tag.height - 2)) if rect.collidelist(names) == -1), None)
        if spot is None:
            return None
        plate = pygame.Surface(tag.size, pygame.SRCALPHA)
        pygame.draw.rect(plate, self.palette.bubble, tag, border_radius=tag.height // 2)
        plate.set_alpha(235)
        surf.blit(plate, spot)
        surf.blit(text, text.get_rect(center=spot.center))
        names.append(spot)
        return spot

    def _arrow(self, size: int, color: RGB, facing: int) -> pygame.Surface:
        """The agent's arrow, drawn four times over and scaled down so its edges are smooth."""
        key = (size, color, facing)
        if key not in self._arrows:
            big = pygame.Surface((4 * size, 4 * size), pygame.SRCALPHA)
            center = (2 * size, 2 * size)
            points = [_rotate((4 * size * px, 4 * size * py), center, facing * math.pi / 2) for px, py in _ARROW]
            pygame.draw.polygon(big, color, points)
            self._arrows[key] = pygame.transform.smoothscale(big, (size, size))
        return self._arrows[key]

    def _glow(self, radius: int, color: RGB) -> pygame.Surface:
        """A glow in the colour, strongest at the centre and fading smoothly to nothing at its rim."""
        key = (radius, color)
        if key not in self._glows:
            glow = pygame.Surface((2 * radius, 2 * radius), pygame.SRCALPHA)
            for y in range(2 * radius):
                for x in range(2 * radius):
                    d = math.hypot(x + 0.5 - radius, y + 0.5 - radius) / radius
                    if d < 1:
                        glow.set_at((x, y), (*color, round(self.palette.halo * math.exp(-4 * d * d) * (1 - d))))
            self._glows[key] = glow
        return self._glows[key]

    def _draw_progress(self, surf: pygame.Surface, state: HouseWorld, agent_id: int, cell: pygame.Rect, ts: int) -> None:
        """An arc round an agent at work, filled as far as its durative action has come; a full ring when its length is unknown."""
        progress = state.agent(agent_id).progress
        if progress is None:
            return
        args = (agent_id, progress.action)
        transition = self._transitions.get(progress.name)
        share = 1.0
        if transition is not None:
            duration = transition.duration_of(state, *args)
            if duration <= 0:
                return
            share = min(1.0, (state.tick - state.transitions[progress.name][args]) / duration)
        ring = cell.inflate(round(0.3 * ts), round(0.3 * ts))
        width = max(1, ts // 8)
        pygame.draw.circle(surf, self.palette.wall, ring.center, ring.width // 2, width)
        pygame.draw.arc(surf, self.palette.progress, ring, math.pi / 2 - 2 * math.pi * share, math.pi / 2, width)

    def _draw_bubble(self, surf: pygame.Surface, text: str, cell: pygame.Rect, ts: int) -> None:
        """What an agent says, in a bubble over its head, kept inside the picture; a bare mark where the tile is too small to read."""
        if ts < _SPEECH_MIN_TILE:
            size = max(3, ts)
            pygame.draw.rect(surf, self.palette.bubble, (cell.centerx - size // 2, cell.top - size, size, size))
            return
        font = self._font(max(15, int(0.6 * ts)))
        width = min(320, max(160, 8 * ts))
        lines = [""]
        for word in text.split():
            candidate = f"{lines[-1]} {word}".strip()
            if not lines[-1] or font.size(candidate)[0] <= width:
                lines[-1] = candidate
            elif len(lines) == 2:
                lines[-1] += "..."
                break
            else:
                lines.append(word)
        pad, tail = 4, max(4, ts // 4)
        rendered = [font.render(line, True, self.palette.bubble_text) for line in lines]
        box = pygame.Rect(0, 0, max(r.get_width() for r in rendered) + 2 * pad, sum(r.get_height() for r in rendered) + 2 * pad)
        box.midbottom = (cell.centerx, cell.top - tail)
        box.clamp_ip(surf.get_rect())
        pygame.draw.polygon(surf, self.palette.bubble, [(cell.centerx - tail, box.bottom - 1), (cell.centerx + tail, box.bottom - 1), (cell.centerx, cell.top)])
        pygame.draw.rect(surf, self.palette.bubble, box, border_radius=pad)
        y = box.top + pad
        for line in rendered:
            surf.blit(line, (box.left + pad, y))
            y += line.get_height()

    def _draw_interaction_zones(self, surf: pygame.Surface, state: HouseWorld, ts: int, origin: tuple[int, int], agent_ids: Iterable[int]) -> None:
        """Shade the cells each of these agents reaches from where it stands."""
        overlay = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        for cell in {cell for agent_id in agent_ids for cell in state.agent(agent_id).front_cells}:
            overlay.fill(self.palette.zone, _cell_rect(cell, ts, origin))
        surf.blit(overlay, (0, 0))

    # Text

    def _blit_label(self, surf: pygame.Surface, text: str, font: pygame.font.Font, rect: pygame.Rect, color: RGB) -> None:
        surf.blit(font.render(text, True, self.palette.shadow), rect.move(1, 1))
        surf.blit(font.render(text, True, color), rect)

    def _font(self, size: int) -> pygame.font.Font:
        if size not in self._fonts:
            pygame.font.init()
            self._fonts[size] = pygame.font.Font(None, size)
        return self._fonts[size]


def _floor_rect(cells, ts: int) -> pygame.Rect:
    xs, ys = [x for x, _ in cells], [y for _, y in cells]
    return pygame.Rect(min(xs) * ts, min(ys) * ts, (max(xs) - min(xs) + 1) * ts, (max(ys) - min(ys) + 1) * ts)


def _cell_rect(cell: tuple[int, int], ts: int, origin: tuple[int, int]) -> pygame.Rect:
    """A cell's pixels in a picture cut from the whole at `origin`."""
    return pygame.Rect(cell[0] * ts - origin[0], cell[1] * ts - origin[1], ts, ts)


def _rotate(point: tuple[float, float], center: tuple[float, float], theta: float) -> tuple[int, int]:
    px, py = point[0] - center[0], point[1] - center[1]
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    return round(px * cos_t - py * sin_t + center[0]), round(px * sin_t + py * cos_t + center[1])
