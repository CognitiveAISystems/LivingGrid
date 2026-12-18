"""What the picture shows of the live scene, free of pygame: where the open items lie, which assets stand solid, what an agent is doing, and what a hovered cell holds."""

from __future__ import annotations

from collections.abc import Callable

from livinggrid.core.world import Entity
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LID

# (indent depth, text, kind) where kind is "name" or "meta": a line of the hover inspector.
Line = tuple[int, str, str]
# The motions of the grid, told as one walk.
_STEPS = {"move_forward", "turn_left", "turn_right"}


def piles(state: HouseWorld) -> dict[tuple[int, int], list[Entity]]:
    """The items lying open, by the cell they are drawn on: those on an asset spread over its footprint, the rest where they lie."""
    on_assets: dict[int, list[Entity]] = {}
    cells: dict[tuple[int, int], list[Entity]] = {}
    for item in state.of(ITEM):
        thing = state.object(item.id)
        root = thing.root
        if not thing.accessible or kind(root) == AGENT:
            continue
        if kind(root) == ASSET:
            on_assets.setdefault(root.id, []).append(item)
        elif thing.cell is not None:
            cells.setdefault(thing.cell, []).append(item)
    for asset_id, items in on_assets.items():
        footprint = sorted(state.space.locations(asset_id))
        for index, item in enumerate(sorted(items, key=lambda item: item.id)):
            cells.setdefault(footprint[index % len(footprint)], []).append(item)
    return cells


def solid(state: HouseWorld) -> set[int]:
    """The assets that block a cell of their own footprint: standing furniture, and a door while it is closed."""
    space = state.space
    return {asset.id for asset in state.of(ASSET) if any(space.blocker(cell) == asset.id for cell in space.locations(asset.id))}


def doing(state: HouseWorld, agent_id: int) -> str:
    """The agent's action in words: its verb, `walk` for a step or a turn, and the name of what it acts on."""
    action = state.agent(agent_id).action
    if action is None:
        return ""
    if action.verb in _STEPS:
        return "walk"
    target = state.entities[action.target].name if isinstance(action.target, int) else ""
    return f"{action.verb.replace('_', ' ')} {target}".strip()


def cell_lines(state: HouseWorld, cell: tuple[int, int], label: Callable[[int], str]) -> list[Line]:
    """Every asset -> part -> contents chain at `cell`, then the items on its floor."""
    lines: list[Line] = []
    for asset_id in state.house.assets_at(cell):
        if lines:
            lines.append((0, "", "meta"))
        lines.extend(_entity_tree(state, asset_id, 0, label))
    floor_items = sorted(placed for placed in state.space.entities_at(cell) if kind(state.entities[placed]) == ITEM and state.object(placed).grounded)
    if floor_items:
        if lines:
            lines.append((0, "", "meta"))
        lines.append((0, "floor:", "meta"))
        for item_id in floor_items:
            lines.extend(_entity_tree(state, item_id, 1, label))
    return lines


def _entity_tree(state: HouseWorld, entity_id: int, indent: int, label: Callable[[int], str]) -> list[Line]:
    """An entity and, while nothing shuts them in, its parts with their contents."""
    lines: list[Line] = [(indent, label(entity_id), "name")]
    for part in state.kids(entity_id, PART):
        if part.name == LID or not state.object(part.id).accessible or state.object(part.id).closed:
            continue
        lines.append((indent + 1, f"on {label(part.id)}:", "meta"))
        items = sorted(item.id for item in state.kids(part.id, ITEM))
        if not items:
            lines.append((indent + 2, "(empty)", "meta"))
        for item_id in items:
            lines.extend(_entity_tree(state, item_id, indent + 2, label))
    return lines
