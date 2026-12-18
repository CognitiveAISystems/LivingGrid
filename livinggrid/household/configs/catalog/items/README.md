# Item catalog contract

Each YAML file in this directory defines a subset of pickupable items.

Each top-level key is the item type.

Multi-word item types and properties use hyphens. Underscores are reserved for
compound references that prefix modifiers to a base type: `red_mug` is a
`mug` with the `red` modifier, while `black_coffee-machine` uses the
hyphenated base type `coffee-machine`.

A modifier always becomes a **property**, whether or not a matching `variants`
entry exists — so only something unchanging may be written as one. Anything
that changes during a run is a state instead: a fried egg is an `egg` that
holds the `fried` state, never a `fried_egg`. A spawned item keeps
only its base type: the `name` of a `red_mug` is `mug`, and the modifier
survives solely as a property. (Assets differ: an asset's `name` keeps the whole
compound string, which is what prop binding matches against.)

Fields:

- `properties.default` - default properties for the item type.
- `properties.variants` - compound-type overrides applied from name prefixes.
  A variant may override `properties`, `predicates` and `parts`, and each one it
  sets *replaces* the base definition's rather than merging with it.
- `predicates` - initial predicate values for the item type.
- `openable` - capability property in `properties.default`; an item with parts gets a `lid` part that keeps its `open`, `locked` and lock states, and every other part lies behind it; an item without parts keeps them itself.
- `switchable` - capability property: the item has a switch, and `powered` holds while it is on.
- `parts` - the parts an item is made of.
- `parts[].properties` - part properties; they become the part's predicates.
- `parts[].type` - part kind, for example `inside` or `bottom`.
- `parts[].items` - item types logically allowed on the part.
  Placement uses this as a compatibility list; quantity demand is declared
  separately.
- `parts[].clutter` - optional override for how many loose items this
  part normally carries at generation, defaulting to the part kind's
  value in `catalog/parts.yaml`. Nothing at runtime reads it.

## Opt-in physical declarations

Static physical parameters belong in properties; mutable values belong in
states, such as damage. Declare concrete initial cross-prop IDs with scenario
`state_refs`, not guessed generated entity IDs.

Finite dry stock uses existing
`loose` and `portions`, with one `scoop-tool` stroke per portion.

`contact-response` declares `drop-intact`, `handle-break` or `shatter` for wiping
the part under the object. `sharp-debris` uses a `brush-tool` and a collecting
part; `spill` uses an `absorbent-tool`. Bare pickup of either is rejected.
Pre-existing hazards use declarative `floor_near` props.
