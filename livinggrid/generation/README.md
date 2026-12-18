# generation

Builds a configured scene into a [`HouseWorld`](../household/README.md). The input is a `SceneConfig`, the asset counts per room, a seeded `Random` and the start time. The same seed gives the same house.

## Pipeline

`Generator(layout, furnisher).generate` runs these steps (`base.py`); `stand` alone runs steps 2–4, which the [editor](../editor/README.md) draws its preview from:

1. **Draw** (`draw_assets`, called before the generator). Each room draws its count of every asset type from its room type's `count` and `up_to`, so the layout can size the room for what it will hold. Scenarios add the assets they order (`PropMaster.order`).
2. **Lay out.** `Layout.lay_out` returns a `HouseGrid` with rooms, doorways and walls.
3. **Rooms and doors.** The room entities are created with their titles, then the house and the outdoors with the clock. A `door` asset is hung in every doorway that has a door; the one with a single room is the entrance.
4. **Furnish.** `Furnisher.furnish` stands the assets.
5. **Stock.** `populate_parts` fills parts from the domain's inventory.
6. **Check.** `unreachable_assets` searches outward from the front doorstep, using the runtime's own `walkable` test and the default reach zone. Any asset left untouched raises `SceneGenerationError`.

`SceneGenerationError` marks a failure that depends on the seed. The caller reseeds and tries again; every other error is a fault in the configuration or the code.

## Procedural layout

`ProceduralLayout` places the rooms as axis-aligned rectangles with a CP-SAT model (OR-Tools).

**Variables.** Each room has a position and a size. The size is bounded by:
- the target derived from `relative_size` and `width_to_height_ratio`, within a tolerance;
- the floor its assets demand (`room_floor_demand`): the deepest asset plus its lane, their area, and the wall they need plus the passages.

Rooms with an aspect ratio of 3 or more become corridors of fixed width, and each room's orientation is sampled.

**Constraints.**
- Rooms do not overlap, and a wall cell separates them.
- Each declared connection makes its two rooms adjacent along a shared side long enough for a door.
- The entrance room sits at the bottom centre of the grid.

**Objective.** Minimise the deviation from target sizes, the bounding box, the total area, and a random weight per adjacency direction.

The solve is restarted up to 10 times. It accepts the first layout that seals almost no outdoor air into courtyards, and otherwise keeps the best one. Solved layouts are cached on disk, keyed by the solver's source, the configuration, the asset counts and the RNG state.

The layout is then cropped onto a grid of its own size with an outdoor margin. Each connection is cut through the wall: a 3-cell doorway at a random point, or an open span along the whole shared wall when the connection is `no_wall`.

## Procedural furnisher

`ProceduralFurnisher` sends each asset to one placer by its catalog fields (`asset_bucket`):

| Bucket | Asset | Placer |
|---|---|---|
| `floor` | solid, fewer than 3 free sides | `placement/floor.py` |
| `free` | solid, 3 or more free sides | `placement/freestanding.py` |
| `hanging` | passable | `placement/hanging.py`, `placement/wall.py` |
| `hosted` | has `host_types` | `placement/hosted.py` |

- **Wall walk.** The floor placer walks the room's wall from just inside its door, in laps, until a lap places nothing. At each spot it tries the required assets in turn. The footprint is oriented against the wall and needs:
  - a front lane, reserved for later arrivals;
  - its declared free sides;
  - the cells in front of the doorways kept clear.
- **Freestanding.** These assets settle into the open floor the walk left.
- **Hanging.** These assets mount on the walked wall, over a host when they have one; nothing hangs behind a `tall` asset.
- **Parented.** These assets are placed once every host stands, beside the host or over it (a chair at its table, a hood over its stove), `host_gap` cells off and facing it.

Every blocking placement must pass `keeps_room_reachable`: the room's floor stays one connected piece, and every blocking asset keeps a free floor cell beside it. When the house config asks for them, a shop shelf and a kerbside bin are then placed outdoors, low and central, where they cut off neither the doorstep nor any part of the yard.

## Stocking

`populate_parts` (`parts.py`, `slots.py`) creates the baseline inventory, and nothing else. A part's allow-list says only where an item *may* rest.

1. Expand each `inventory.yaml` entry of the scene's domain into units:
   - the count is drawn from `min..max` once per room that answers to the key, multiplied by the residents when `per_resident` is set, with a `floor` minimum;
   - a compound key may name a room (`kitchen_waffle_towel`) and modifiers;
   - `contains` declares what rides inside a unit.
2. Place the units that name their assets or carry contents first, then the rest, in shuffled order.
3. For each unit, choose a part (`PlacementRules.place`):
   - candidates are the parts whose allow-list holds the type, filtered by room, asset and part type;
   - the choice is weighted by the clutter budget the part has left;
   - owned items prefer their owner's assets.
4. Put the declared contents inside the placed item, recursively.

A part's `clutter` is how many loose objects it carries at generation. `per_resident` sets, such as plates for each resident, are stored without drawing on that budget.
