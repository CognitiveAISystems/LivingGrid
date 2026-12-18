"""Assets placed beside or over a host: a chair at its table, a cooker hood over its stove."""

from __future__ import annotations

import random
from collections.abc import Iterator


from livinggrid.household.catalog import AssetDef
from livinggrid.core.space import Cell
from ...base import SceneGenerationError
from ..plot import Plot, box, orient_footprint_for_wall
from . import Site, keeps_room_reachable
from .wall import try_mount
from livinggrid.core.world import Entity
from livinggrid.household.model.graph import ASSET


def place(site: Site, queued: list[tuple[Plot, dict[str, int]]], rng: random.Random) -> None:
    """Place every room's hosted assets, once all the hosts stand."""
    occupied = {cell for asset in site.state.of(ASSET) for cell in site.state.space.locations(asset.id)}
    for room, assets in queued:
        for asset_type, count in assets.items():
            spec = site.config.catalog.asset(asset_type)
            for _ in range(count):
                if spec.host_placement == "over":
                    # A wall asset that finds no wall is skipped, not fatal,
                    # the way the hanging walk has always treated one.
                    _mount_one(site, room, asset_type, rng)
                elif not _place_one(site, room, asset_type, occupied, rng):
                    raise SceneGenerationError(f"Failed to place hosted asset_type={asset_type} in room_id={room.id}")


def _place_one(site: Site, room: Plot, asset_type: str, occupied: set[Cell], rng: random.Random) -> bool:
    spec = site.config.catalog.asset(asset_type)
    passages, reserved = site.passages.get(room.id, set()), site.reserved.get(room.id, {})
    for footprint, owner, facing in _spots(site, room, asset_type, spec, rng):
        if footprint & occupied:
            continue
        if footprint & passages or any(cell in reserved and reserved[cell] != owner for cell in footprint):
            continue
        if not all(room.contains(cell) for cell in footprint):
            continue
        # Last, because it floods the room and the cheap tests reject most candidates.
        if not spec.passable and not keeps_room_reachable(site.state, room, footprint):
            continue
        site.state.add_asset(asset_type, min(footprint), footprint, facing=facing)
        occupied |= footprint
        return True
    return False


def _spots(site: Site, room: Plot, asset_type: str, spec: AssetDef, rng: random.Random) -> Iterator[tuple[set[Cell], int | None, int]]:
    """Where the asset may stand, best first, with the host it would stand at and its facing, toward the host."""
    grid = site.state.space
    hosts = _hosts_in_room(site, room, asset_type, rng)
    # One cell wider than asked, so a tight room still seats the asset.
    for gap in range(spec.host_gap, spec.host_gap + 2):
        for host_asset in hosts:
            cells = grid.locations(host_asset.id)
            # The host stands in for a wall: a coffee table lies along the
            # sofa the same way it would lie along the wall behind it. Its
            # long faces come first: a sofa is approached from the front.
            for side in _sides_by_reach(cells):
                size = orient_footprint_for_wall(spec.width, spec.height, side, spec.wall_side)
                if size is None:
                    continue
                around = _candidates_beside(cells, size, side, gap)
                rng.shuffle(around)
                for base, facing in around:
                    yield box(base, size), host_asset.id, facing
    # Nowhere at a table of its own: anywhere in the room beats not existing.
    positions = [
        (x0, y0)
        for y0 in range(room.y_min, room.y_max - spec.height + 2)
        for x0 in range(room.x_min, room.x_max - spec.width + 2)
    ]
    rng.shuffle(positions)
    for base in positions:
        yield box(base, (spec.width, spec.height)), None, 1


def _hosts_in_room(site: Site, room: Plot, asset_type: str, rng: random.Random) -> list[Entity]:
    """The room's assets this asset names as a host, in random order; `[sink]` finds a `kitchen_sink`."""
    catalog = site.config.catalog
    host_types = catalog.asset(asset_type).host_types
    hosts = [
        asset
        for asset in site.state.of(ASSET)
        if site.state.object(asset.id).room == room.id and catalog.split_asset(asset.name)[0] in host_types
    ]
    rng.shuffle(hosts)
    return hosts


def _mount_one(site: Site, room: Plot, asset_type: str, rng: random.Random) -> None:
    """Hang the asset on the wall over its host, or anywhere the wall allows."""
    wall_path = room.wall_path()
    for host_asset in _hosts_in_room(site, room, asset_type, rng):
        host = frozenset(site.state.space.locations(host_asset.id))
        if room.wall_of(host) is None:
            continue
        # Sorted, so the asset starts at the host's near end and covers most of it.
        for cell in sorted(host.intersection(wall_path)):
            spot = room.spot_on(wall_path, cell)
            if spot is not None and try_mount(site, room, spot, asset_type, host) is not None:
                return
    for cell in rng.sample(wall_path, len(wall_path)):
        spot = room.spot_on(wall_path, cell)
        if spot is not None and try_mount(site, room, spot, asset_type) is not None:
            return


def _sides_by_reach(cells: frozenset[Cell]) -> tuple[str, str]:
    """The host's axes, its long faces first."""
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    taller = max(ys) - min(ys) > max(xs) - min(xs)
    return ("left", "top") if taller else ("top", "left")


def _candidates_beside(cells: frozenset[Cell], size: tuple[int, int], side: str, gap: int) -> list[tuple[Cell, int]]:
    """Base positions along one axis of the host, `gap` cells off it, each with the facing toward the host."""
    w, h = size
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    if side == "top":
        return [((x0, y_min - h - gap), 1) for x0 in range(x_min - w + 1, x_max + 1)] + [
            ((x0, y_max + 1 + gap), 3) for x0 in range(x_min - w + 1, x_max + 1)
        ]
    return [((x_min - w - gap, y0), 0) for y0 in range(y_min - h + 1, y_max + 1)] + [
        ((x_max + 1 + gap, y0), 2) for y0 in range(y_min - h + 1, y_max + 1)
    ]
