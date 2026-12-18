# Asset catalog contract

Each YAML file in this directory defines a subset of assets.

Each top-level key is the `asset_type`.

Multi-word asset types and properties use hyphens. Underscores are reserved for
compound references that prefix modifiers to a base type: for example,
`workbench_desk` selects the `workbench` variant of `desk`, while
`black_coffee-machine` applies `black` to the `coffee-machine` type.

A modifier always becomes a **property**, whether or not a matching `variants`
entry exists — so only something unchanging may be written as one; anything
that changes during a run is a state instead. Unlike items, an asset keeps its
whole compound string as its `name`. A modified prop such as
`workbench_desk` requires that exact variant; an unmodified `desk` prop may
bind any catalog variant with the same base type. Item-to-part compatibility
normalizes compound item declarations to their catalog base type.

Fields:

- `properties.default` - default properties for the base asset type.
- `properties.variants` - compound-type overrides applied from name prefixes.
  A variant may override the sizing and placement fields below as well as
  `properties`, `predicates` and `parts`, and each one it sets *replaces* the
  base definition's rather than merging with it.
- `predicates` - initial predicate values for the asset type.
- `width` - asset width in grid cells.
- `height` - asset height in grid cells.
- `passable` - whether the asset blocks agent movement.
- `openable` - capability property in `properties.default`; an asset with parts gets a `lid` part that keeps its `open`, `locked` and lock states; an asset without parts, like the door between rooms, keeps them itself.
- `switchable` - capability property: the asset has a switch, and `powered` holds while it is on.
- `parts` - the parts an asset is made of.
- `parts[].properties` - part properties; they become the part's predicates.
- `parts[].type` - part kind, for example `shelf`, `drawer`, `burner`, `seat`.
- `parts[].behind_lid` - whether the part sits behind the lid its holder gets for being `openable`.
- `parts[].items` - item types logically allowed on the part. Inventory,
  persona, and scenario provisioning select among these compatible positions;
  no domain spawns every listed item.
- `parts[].clutter` - optional override for how many loose items this
  part normally carries, defaulting to the part kind's value in
  `catalog/parts.yaml`. Generation reads it; nothing at runtime does. Zero
  is meaningful and common: an oven is not a cupboard, a bin is not a larder.
  The override is how one asset departs from its type's default —
  a whiteboard's `board` holds its markers and a toilet's `bowl` holds the
  spare roll, while every other `board` and `bowl` stays at zero.
- `tall` - prevents wall assets above.
- `free_sides` - sides that must stay free for approach.
- `wall_side` - which side faces the wall: `long` or `short`.
- `host_types` - companion asset types for generation, matched on
  the host's base type: `[sink]` finds a `kitchen_sink`.
- `host_placement` - `beside` (the default) stands the asset next to its
  host on the floor; `over` hangs it on the wall the host stands against,
  and so needs `passable: true`. Either way, an asset whose host is absent or
  has no room to spare is placed the ordinary way instead.
- `host_gap` - cells left between a `beside` asset and its host, default 0:
  a dining chair tucks in, a coffee table keeps its distance.

Asset configs describe possible/common-sense placement. Item quantities come
from the domain's `catalog/inventory.yaml` baseline, persona belongings, and
active `Scenario.props`.

## Opt-in physical declarations

Static physical parameters belong in properties; mutable values belong in
states, such as damage. Declare concrete initial cross-prop IDs with scenario
`state_refs`, not guessed generated entity IDs.

A `hand-operated` door opens and closes only with a free hand.
