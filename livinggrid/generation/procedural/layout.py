"""The procedural layout: rooms placed by a constraint solver, sized for their assets, walled with doors between them."""

from __future__ import annotations

import hashlib
import json
import math
import os
import pickle
import random
from pathlib import Path

from ortools.sat.python import cp_model

from livinggrid.household.catalog import SceneConfig
from livinggrid.household.model.space import HouseGrid
from ..base import AssetCounts, Layout, SceneGenerationError
from .placement import floor
from .placement.floor import room_floor_demand
from .plot import Plot


# Geometry
DEFAULT_ROOM_SIZE = 6
MIN_ROOM_SIZE = 3
DOOR_WIDTH = 3
CORRIDOR_ASPECT_RATIO_MIN = 3.0
CORRIDOR_WIDTH_MIN = 8
CORRIDOR_WIDTH_MAX = 10
# Outdoors kept around the house once the layout is cropped onto its own grid. The
# wall ring takes one of it, and the four left over are what a two-deep shop shelf
# needs to stand outdoors with a lane on either side of it.
OUTDOOR_MARGIN = 5
# How far a room may sit from its declared size. Two cells over two dozen rooms
# and as many hard adjacencies starved the solver; four is what makes the office
# graph solvable at all.
SIZE_TOLERANCE = 4

# CP-SAT objective weights
SIZE_OBJECTIVE_WEIGHT = 20
COMPACTNESS_OBJECTIVE_WEIGHT = 20
# What a cell of floor costs. A room forced past its declared size by the wall
# its assets need has many shapes to grow into, and without this the solver
# picks among them at random — squaring the room is what leaves it looking empty.
AREA_OBJECTIVE_WEIGHT = 1

# Entrance placement (fractions of grid dimensions)
ENTRANCE_BOTTOM_OFFSET_RATIO = 0.05
ENTRANCE_DOOR_BAND_RATIO = 0.2

# Solver parameters
LAYOUT_SOLVER_DETERMINISTIC_TIME = 2.0
LAYOUT_SOLVER_RESTARTS = 10
ALLOW_ROOM_ROTATION = True
# How much of the envelope may be sealed into courtyards before the layout is
# resolved again. A house of two dozen rooms almost never seals none, and every
# restart costs a full solve; nothing is placed in a courtyard, so it only shows.
TRAPPED_AIR_TOLERANCE = 0.005

# Solved layouts, keyed by everything the solve reads, including the solver's own source.
LAYOUT_CACHE = Path.home() / ".cache" / "livinggrid" / "layouts"
LAYOUT_CODE = hashlib.sha256(Path(__file__).read_bytes() + Path(floor.__file__).read_bytes()).hexdigest()


class ProceduralLayout(Layout):
    def __init__(self) -> None:
        self._config: SceneConfig | None = None
        self._room_assets: dict[str, dict[str, int]] = {}
        self._rng: random.Random | None = None
        self._room_refs_by_name: dict[str, object] = {}
        self._rotated_room_names: set[str] = set()

    def lay_out(self, config: SceneConfig, assets: AssetCounts, rng: random.Random) -> HouseGrid:
        """Solve the layout and wall it: the rooms in the order of their plan names, a gap for every passage."""
        self._config = config
        self._room_assets = assets
        self._rng = rng
        self._room_refs_by_name = {room.name: room for room in config.house.rooms}
        self.width = config.house.grid.cols
        self.height = config.house.grid.rows

        rooms = self._crop_to_layout(self._generate_room_layout())
        grid = HouseGrid(self.width, self.height)
        for number, room in enumerate(rooms, 1):
            grid.add_room(number, set(room.cells()))
        self._cut_connections(grid, rooms)
        for room in rooms:
            if self._is_entrance(room.title):
                grid.add_doorway(self._build_entrance_door(room))
        grid.raise_walls()
        return grid

    def _crop_to_layout(self, rooms: list[Plot]) -> list[Plot]:
        """Move the layout onto a grid of its own size, with outdoors left around it.

        The configured grid is the canvas the solver lays rooms out on, and it
        is deliberately roomier than the house: what the scene keeps is the
        house plus the margin the outdoor assets stand on.
        """
        dx = min(room.x_min for room in rooms) - OUTDOOR_MARGIN
        dy = min(room.y_min for room in rooms) - OUTDOOR_MARGIN
        for room in rooms:
            room.x_min -= dx
            room.x_max -= dx
            room.y_min -= dy
            room.y_max -= dy
        self.width = max(room.x_max for room in rooms) + 1 + OUTDOOR_MARGIN
        self.height = max(room.y_max for room in rooms) + 1 + OUTDOOR_MARGIN
        return rooms

    def _generate_room_layout(self) -> list[Plot]:
        """The solved layout, read from the cache when this exact solve has run before."""
        key = hashlib.sha256(pickle.dumps((
            LAYOUT_CODE,
            self._config.model_dump_json(),
            json.dumps(self._room_assets, sort_keys=True),
            self._rng.getstate(),
        ))).hexdigest()
        path = LAYOUT_CACHE / f"{key}.pkl"
        if path.exists():
            rooms, rng_state = pickle.loads(path.read_bytes())
            self._rng.setstate(rng_state)
            return rooms
        rooms = self._solve_layouts()
        LAYOUT_CACHE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(pickle.dumps((rooms, self._rng.getstate())))
        os.replace(tmp, path)
        return rooms

    def _solve_layouts(self) -> list[Plot]:
        room_names = [room.name for room in self._config.house.rooms]
        if not room_names:
            raise ValueError("Config has no rooms")
        self._validate_connections(room_names)

        best_rooms: list[Plot] | None = None
        best_trapped_air: float | None = None
        restarts = max(1, LAYOUT_SOLVER_RESTARTS)
        for _ in range(restarts):
            self._sample_room_orientations()
            rooms = self._solve_room_layout(room_names)
            if rooms is None:
                continue
            trapped_air = self._trapped_air_fraction(rooms)
            if trapped_air <= TRAPPED_AIR_TOLERANCE:
                return rooms
            if best_trapped_air is None or trapped_air < best_trapped_air:
                best_rooms = rooms
                best_trapped_air = trapped_air

        if best_rooms is not None:
            return best_rooms

        raise SceneGenerationError(
            f"Strict solver could not satisfy the room graph after {restarts} attempts."
        )

    def _sample_room_orientations(self) -> None:
        if ALLOW_ROOM_ROTATION:
            self._rotated_room_names = {
                room.name for room in self._config.house.rooms if self._rng.random() < 0.5
            }
        else:
            self._rotated_room_names = set()

    def _solve_room_layout(self, room_names: list[str]) -> list[Plot] | None:
        model = cp_model.CpModel()
        room_vars = self._build_room_vars(model, room_names)
        self._add_non_overlap(model, room_names, room_vars)
        edge_bools = self._add_connection_constraints(model, room_vars)
        self._add_objective(model, room_names, room_vars, edge_bools)

        solver = cp_model.CpSolver()
        solver.parameters.max_deterministic_time = LAYOUT_SOLVER_DETERMINISTIC_TIME
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = self._rng.randint(1, 1_000_000)
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None

        return sorted(
            [
                Plot(
                    solver.Value(vars_["x"]),
                    solver.Value(vars_["y"]),
                    solver.Value(vars_["x"]) + solver.Value(vars_["w"]) - 1,
                    solver.Value(vars_["y"]) + solver.Value(vars_["h"]) - 1,
                    title=name,
                )
                for name, vars_ in room_vars.items()
            ],
            key=lambda room: room.title,
        )

    def _trapped_air_fraction(self, rooms: list[Plot]) -> float:
        """How much of the layout's envelope is sealed into courtyards."""
        x0 = max(0, min(room.x_min for room in rooms) - 2)
        y0 = max(0, min(room.y_min for room in rooms) - 2)
        x1 = min(self.width - 1, max(room.x_max for room in rooms) + 2)
        y1 = min(self.height - 1, max(room.y_max for room in rooms) + 2)
        blocked: set[tuple[int, int]] = set()
        for room in rooms:
            for x in range(max(x0, room.x_min - 1), min(x1, room.x_max + 1) + 1):
                for y in range(max(y0, room.y_min - 1), min(y1, room.y_max + 1) + 1):
                    blocked.add((x, y))

        stack = [(x, y) for x in range(x0, x1 + 1) for y in (y0, y1) if (x, y) not in blocked] + [
            (x, y) for y in range(y0 + 1, y1) for x in (x0, x1) if (x, y) not in blocked
        ]
        reachable: set[tuple[int, int]] = set()
        while stack:
            cell = stack.pop()
            if cell in reachable or cell in blocked:
                continue
            x, y = cell
            if x < x0 or x > x1 or y < y0 or y > y1:
                continue
            reachable.add(cell)
            stack.extend([(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)])

        envelope_area = (x1 - x0 + 1) * (y1 - y0 + 1)
        return (envelope_area - len(blocked) - len(reachable)) / envelope_area

    def _validate_connections(self, room_names: list[str]) -> None:
        known = set(room_names)
        for connection in self._config.house.connections:
            if len(connection.rooms) != 2:
                raise ValueError(f"Connection must contain exactly two rooms: {connection.rooms!r}")
            missing = [room for room in connection.rooms if room not in known]
            if missing:
                raise ValueError(f"Connection references unknown rooms: {missing}")

    def _build_room_vars(
        self,
        model: cp_model.CpModel,
        room_names: list[str],
    ) -> dict[str, dict[str, cp_model.IntVar]]:
        room_vars: dict[str, dict[str, cp_model.IntVar]] = {}
        for name in room_names:
            target_w, target_h = self._target_size(name)
            demand_side, demand_area, demand_perimeter = room_floor_demand(self._room_assets[name], self._config.catalog)
            # `demand_side` is the deepest asset plus the lane it faces, so a room
            # narrower than it cannot hold that asset whatever the house declared.
            min_w = max(MIN_ROOM_SIZE, demand_side, target_w - SIZE_TOLERANCE)
            max_w = max(min_w, target_w + SIZE_TOLERANCE)
            min_h = max(MIN_ROOM_SIZE, demand_side, target_h - SIZE_TOLERANCE)
            max_h = max(min_h, target_h + SIZE_TOLERANCE)
            ref = self._room_refs_by_name[name]
            if ref.width_to_height_ratio >= CORRIDOR_ASPECT_RATIO_MIN:
                if name in self._rotated_room_names:
                    min_w, max_w = CORRIDOR_WIDTH_MIN, CORRIDOR_WIDTH_MAX
                else:
                    min_h, max_h = CORRIDOR_WIDTH_MIN, CORRIDOR_WIDTH_MAX
            # The assets set a hard floor under both the room's area and its
            # wall, and `relative_size` only says how much roomier than that it is.
            # Neither may be capped by the declared size: a room too small for
            # what it holds fails placement outright, however the house sized it.
            required_perimeter = demand_perimeter + self._passage_perimeter(name)
            # Growing the longer side keeps a room that needs more wall long
            # rather than square, which is both the cheaper floor and the truer shape.
            while max_w * max_h < demand_area or 2 * (max_w + max_h) < required_perimeter:
                max_w, max_h = (max_w + 1, max_h) if max_w >= max_h else (max_w, max_h + 1)

            x = model.NewIntVar(1, self.width - MIN_ROOM_SIZE - 1, f"{name}_x")
            y = model.NewIntVar(1, self.height - MIN_ROOM_SIZE - 1, f"{name}_y")
            w = model.NewIntVar(min_w, max_w, f"{name}_w")
            h = model.NewIntVar(min_h, max_h, f"{name}_h")
            x_end = model.NewIntVar(1, self.width - 1, f"{name}_x_end")
            y_end = model.NewIntVar(1, self.height - 1, f"{name}_y_end")

            model.Add(x_end == x + w)
            model.Add(y_end == y + h)
            model.Add(x_end <= self.width - 1)
            model.Add(y_end <= self.height - 1)
            # The floor has to hold the assets the room is furnished with.
            area = model.NewIntVar(min_w * min_h, max_w * max_h, f"{name}_area")
            model.AddMultiplicationEquality(area, [w, h])
            model.Add(area >= demand_area)
            model.Add(2 * (w + h) >= required_perimeter)

            if self._is_entrance(name):
                bottom_offset = int(self.height * ENTRANCE_BOTTOM_OFFSET_RATIO)
                model.Add(y_end == self.height - 1 - bottom_offset)
                half_band = int(self.width * ENTRANCE_DOOR_BAND_RATIO) // 2
                center_x = self.width // 2
                band_lo = center_x - half_band
                band_hi = center_x + half_band - 1
                model.Add(x <= band_hi - 1)
                model.Add(x_end >= band_lo + 2)

            room_vars[name] = {
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "x_end": x_end,
                "y_end": y_end,
                "area": area,
            }
        return room_vars

    def _add_non_overlap(
        self,
        model: cp_model.CpModel,
        room_names: list[str],
        room_vars: dict[str, dict[str, cp_model.IntVar]],
    ) -> None:
        for index, a in enumerate(room_names):
            for b in room_names[index + 1 :]:
                av = room_vars[a]
                bv = room_vars[b]
                a_left = model.NewBoolVar(f"{a}_left_{b}")
                b_left = model.NewBoolVar(f"{b}_left_{a}")
                a_above = model.NewBoolVar(f"{a}_above_{b}")
                b_above = model.NewBoolVar(f"{b}_above_{a}")

                model.Add(av["x"] + av["w"] + 1 <= bv["x"]).OnlyEnforceIf(a_left)
                model.Add(bv["x"] + bv["w"] + 1 <= av["x"]).OnlyEnforceIf(b_left)
                model.Add(av["y"] + av["h"] + 1 <= bv["y"]).OnlyEnforceIf(a_above)
                model.Add(bv["y"] + bv["h"] + 1 <= av["y"]).OnlyEnforceIf(b_above)
                model.AddBoolOr([a_left, b_left, a_above, b_above])

    def _add_connection_constraints(
        self,
        model: cp_model.CpModel,
        room_vars: dict[str, dict[str, cp_model.IntVar]],
    ) -> list[cp_model.BoolVar]:
        chosen: list[cp_model.BoolVar] = []
        for connection in self._config.house.connections:
            a, b = connection.rooms
            av = room_vars[a]
            bv = room_vars[b]
            a_left = model.NewBoolVar(f"edge_{a}_left_{b}")
            b_left = model.NewBoolVar(f"edge_{b}_left_{a}")
            a_above = model.NewBoolVar(f"edge_{a}_above_{b}")
            b_above = model.NewBoolVar(f"edge_{b}_above_{a}")
            model.AddExactlyOne(a_left, b_left, a_above, b_above)
            chosen.extend([a_left, b_left, a_above, b_above])

            self._enforce_horizontal_door(model, av, bv, a_left)
            self._enforce_horizontal_door(model, bv, av, b_left)
            self._enforce_vertical_door(model, av, bv, a_above)
            self._enforce_vertical_door(model, bv, av, b_above)
        return chosen

    def _enforce_horizontal_door(
        self,
        model: cp_model.CpModel,
        left: dict[str, cp_model.IntVar],
        right: dict[str, cp_model.IntVar],
        active: cp_model.BoolVar,
    ) -> None:
        t = model.NewIntVar(0, self.height, f"door_y_{active.Name()}")
        model.Add(left["x"] + left["w"] + 1 == right["x"]).OnlyEnforceIf(active)
        model.Add(t >= left["y"]).OnlyEnforceIf(active)
        model.Add(t >= right["y"]).OnlyEnforceIf(active)
        model.Add(t + DOOR_WIDTH <= left["y"] + left["h"]).OnlyEnforceIf(active)
        model.Add(t + DOOR_WIDTH <= right["y"] + right["h"]).OnlyEnforceIf(active)

    def _enforce_vertical_door(
        self,
        model: cp_model.CpModel,
        above: dict[str, cp_model.IntVar],
        below: dict[str, cp_model.IntVar],
        active: cp_model.BoolVar,
    ) -> None:
        t = model.NewIntVar(0, self.width, f"door_x_{active.Name()}")
        model.Add(above["y"] + above["h"] + 1 == below["y"]).OnlyEnforceIf(active)
        model.Add(t >= above["x"]).OnlyEnforceIf(active)
        model.Add(t >= below["x"]).OnlyEnforceIf(active)
        model.Add(t + DOOR_WIDTH <= above["x"] + above["w"]).OnlyEnforceIf(active)
        model.Add(t + DOOR_WIDTH <= below["x"] + below["w"]).OnlyEnforceIf(active)

    def _add_objective(
        self,
        model: cp_model.CpModel,
        room_names: list[str],
        room_vars: dict[str, dict[str, cp_model.IntVar]],
        edge_bools: list[cp_model.BoolVar],
    ) -> None:
        terms: list[cp_model.LinearExpr] = []
        min_x = model.NewIntVar(0, self.width, "bbox_min_x")
        min_y = model.NewIntVar(0, self.height, "bbox_min_y")
        max_x = model.NewIntVar(0, self.width, "bbox_max_x")
        max_y = model.NewIntVar(0, self.height, "bbox_max_y")
        model.AddMinEquality(min_x, [room_vars[name]["x"] for name in room_names])
        model.AddMinEquality(min_y, [room_vars[name]["y"] for name in room_names])
        model.AddMaxEquality(max_x, [room_vars[name]["x_end"] for name in room_names])
        model.AddMaxEquality(max_y, [room_vars[name]["y_end"] for name in room_names])
        terms.extend(
            [
                COMPACTNESS_OBJECTIVE_WEIGHT * (max_x - min_x),
                COMPACTNESS_OBJECTIVE_WEIGHT * (max_y - min_y),
            ]
        )

        for name in room_names:
            target_w, target_h = self._target_size(name)
            # Bounded by the grid rather than by the tolerance: a room whose
            # assets demand more than its declared size deviates further.
            dev_w = model.NewIntVar(0, self.width, f"{name}_dev_w")
            dev_h = model.NewIntVar(0, self.height, f"{name}_dev_h")
            model.AddAbsEquality(dev_w, room_vars[name]["w"] - target_w)
            model.AddAbsEquality(dev_h, room_vars[name]["h"] - target_h)
            terms.extend([SIZE_OBJECTIVE_WEIGHT * dev_w, SIZE_OBJECTIVE_WEIGHT * dev_h])
            terms.append(AREA_OBJECTIVE_WEIGHT * room_vars[name]["area"])

        for edge_bool in edge_bools:
            terms.append(self._rng.randint(0, 10) * edge_bool.Not())

        model.Minimize(sum(terms))

    def _passage_perimeter(self, room_id: int) -> int:
        """The wall a room's passages take away from its assets.

        A door costs its own width; a `no_wall` connection costs the whole
        shared wall, whose length is the smaller room's extent along it — and
        which of its two sides that is, only the solved layout knows.
        """
        cost = 0
        for connection in self._config.house.connections:
            if room_id not in connection.rooms:
                continue
            if not connection.no_wall:
                cost += DOOR_WIDTH
                continue
            cost += min(sum(self._target_size(name)) // 2 for name in connection.rooms)
        return cost

    def _target_size(self, room_id: int) -> tuple[int, int]:
        ref = self._room_refs_by_name[room_id]
        total_area = self._config.house.grid.rows * self._config.house.grid.cols
        room_area = total_area * ref.relative_size
        ratio = ref.width_to_height_ratio
        if room_id in self._rotated_room_names:
            ratio = 1.0 / max(ratio, 0.01)
        height = max(MIN_ROOM_SIZE, int(math.sqrt(room_area / max(ratio, 0.01))))
        width = max(MIN_ROOM_SIZE, int(room_area / max(height, 1)))
        return (width, height)

    def _cut_connections(self, grid: HouseGrid, rooms: list[Plot]) -> None:
        """Open each connection in the wall between its rooms: a doorway, or an open span when it has no wall."""
        room_by_id = {room.title: room for room in rooms}
        for connection in self._config.house.connections:
            a = room_by_id.get(connection.rooms[0])
            b = room_by_id.get(connection.rooms[1])
            if a is None or b is None:
                continue
            footprint = self._build_door_between_rooms(a, b, no_wall=connection.no_wall)
            if footprint is None:
                continue
            grid.add_doorway(footprint, door=not connection.no_wall)

    def _build_door_between_rooms(
        self,
        a: Plot,
        b: Plot,
        *,
        no_wall: bool = False,
    ) -> set[tuple[int, int]] | None:
        if b.x_min == a.x_max + 2 or b.x_max == a.x_min - 2:
            wall_x = a.x_max + 1 if b.x_min == a.x_max + 2 else b.x_max + 1
            return self._build_door(
                wall_x,
                max(a.y_min, b.y_min),
                min(a.y_max, b.y_max),
                horizontal=False,
                no_wall=no_wall,
            )
        if b.y_min == a.y_max + 2 or b.y_max == a.y_min - 2:
            wall_y = a.y_max + 1 if b.y_min == a.y_max + 2 else b.y_max + 1
            return self._build_door(
                wall_y,
                max(a.x_min, b.x_min),
                min(a.x_max, b.x_max),
                horizontal=True,
                no_wall=no_wall,
            )
        return None

    def _build_door(
        self,
        wall: int,
        lo: int,
        hi: int,
        *,
        horizontal: bool,
        no_wall: bool = False,
    ) -> set[tuple[int, int]] | None:
        if hi - lo + 1 < DOOR_WIDTH:
            return None
        if no_wall:
            if horizontal:
                return {(x, wall) for x in range(lo, hi + 1)}
            return {(wall, y) for y in range(lo, hi + 1)}
        center = self._rng.randint(lo + 1, hi - 1)
        if horizontal:
            return {(center - 1, wall), (center, wall), (center + 1, wall)}
        return {(wall, center - 1), (wall, center), (wall, center + 1)}

    def _build_entrance_door(self, room: Plot) -> set[tuple[int, int]]:
        """The front door, anywhere along the entrance room's outward wall."""
        cx = self._rng.randint(room.x_min + 2, room.x_max - 2)
        wall_y = room.y_max + 1
        return {(cx - 1, wall_y), (cx, wall_y), (cx + 1, wall_y)}

    def _is_entrance(self, room_name: str) -> bool:
        return "entrance" in self._room_refs_by_name[room_name].type.split("_")

