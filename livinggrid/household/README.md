# household

The domain of a home or an office over [`core`](../core/README.md). `model` holds the state and its views, `model/space` the house grid, `catalog` the types and scenes, and `transitions` the mechanics, which are listed in [transitions.md](transitions.md). How a mechanic is added: [Adding transitions](../../docs/adding-transitions.md).

## State

**Kinds and the graph.** Every entity has a `kind`: `outdoors`, `house`, `room`, `asset`, `item`, `part` or `agent`. Each entity hangs off one parent, and the relation is stored as a predicate holding the parent's id:
- a part is `part_of` its holder;
- an item lies `on` a part;
- everything else stands `in` its place.

This gives the tree outdoors → house → room → {asset, agent, floor item} → part → item → part → …, so containment nests to any depth. `GraphWorld` indexes the relation in `parents` and `children` and rewrites predicate and indexes together.

**Space.** Only what stands on its own has a place in space: rooms, assets, agents and items on the floor. Anything else covers the cells of its root, the outermost object it belongs to. `HouseWorld` edits the parent and the place together (`add_asset`, `add_item`, `add_agent`, `move`, `relocate`, `remove`).

**Views.** `Object`, `Part`, `Asset`, `Agent`, `Outdoors`, `House` and `Room` read the state on every call and hold only an id. An object is `accessible` when no shut gate lies between it and the open air. A gate is either a shut openable part, or the shut `lid` of a holder whose part is `behind_lid`. A shut oven door therefore hides its shelf but leaves the hob in reach. `Object.predicates` reads an object with what its lid keeps, so a cabinet reads open while its lid is; `Object.rooms` names the rooms its cells lie in, two for a door; `Agent.posture` is the posture of the station it occupies, or `fallen`.

## The house grid

`ObstacleGrid` keeps two indexes:
- **solid** cells stop agents;
- **opaque** cells stop sight.

A door is placed solid and opaque. Whether it stops anything now is asked of `passes`, which the state answers from `open`.

`HouseGrid` lays out rooms, doorways (with a door or an open span) and the walls that `raise_walls` builds around them. In a doorway cell `rooms_at` returns both rooms.

## Agents

**Actions are predicates.** An `Action` is written onto its agent as `action` plus one `action-<field>` predicate per field. `HouseholdEnv.step(actions)` runs a tick in three steps:
1. Write the actions. A `wait` given during durative work succeeds at once and keeps the work running.
2. Step the transitions. Each `ActionTransition` applies to the agents whose `action` names its verb. Several transitions may share a verb; their preconditions exclude each other, so at most one starts.
3. Derive each result from the trace:
   - `succeeded` if the action was applied;
   - `running` if work on it is under way;
   - otherwise `failed`, with the first reason a transition of that verb gives in `refused` (`not_reachable`, `hands_full`, `blocked`, `precondition_failed`), or `unsupported_action` when no transition has the verb.

`Finish` drops the action once no work on it remains. An agent that is `fallen` acts only through transitions marked `while_fallen`.

**Senses.** Reach and sight are predicates. A shape is one of:
- `rect WxD`: W wide and D deep in front of the agent;
- `cone N`: N rows from the agent's own cell;
- `disc R`: every cell within radius R;
- `cells a,s …`: the `(ahead, aside)` offsets listed.

Sight may instead be an extent: `room`, `next_room` or `house`. The defaults are `rect 3x2` and `cone 8`. A scene file writes a shape as a mapping, `{rect: [3, 3]}`.

- **Reach.** The reach shape is laid before the pose and cut at walls and at other rooms. `can_reach` holds when the target is accessible and its root is the agent itself, an asset in that zone or underfoot, or a floor item in it.
- **Sight.** A shape keeps the cells a Bresenham ray from the agent's cell reaches without crossing an opaque cell, so a closed door is seen and what lies behind it is not. An extent covers whole rooms. `perceived` is what the agent holds, plus every accessible object in its sight.
- **Hearing.** A transition with a `loudness` extent is heard by the present agents in the rooms that extent covers from its first argument; `heard_by(state, applied)` answers on the tick it was applied, from the `LOUDNESS` table of transitions.

An agent off stage (without `present`) stands nowhere, perceives only what it holds, and hears nothing.

## Time and the tick

House time is the outdoors' `time` predicate in seconds, advanced by `Clock`. The core tick only counts steps. `household_transitions()` fixes the order of causation within a tick:

$$T = T_{\text{world}} \circ T_{\text{durative}} \circ T_{\text{instant}}$$

Instant actions run first, then durative actions and `Finish`, then what the house does by itself, ending with the clock.

## Catalog and scenes

A compound name `fiction_book_shelf` resolves to the longest known base type plus modifiers.
- Each modifier becomes a property.
- A modifier that also names a variant overrides the definition field by field.
- An asset keeps its full name; an item keeps its base type.

`ConfigLoader.load_scene` assembles a `SceneConfig` from the scene, the house plan, room types, personas and the catalog. The field contracts are in [assets](configs/catalog/assets/README.md) and [items](configs/catalog/items/README.md).
