# Terms

One word per meaning, by layer. Code, comments and docs use these words.

## core

- `Entity` — one member of the world: an id, a name, and predicates.
- `predicate` — one named fact of an entity (`bool | int | str`); all domain data is predicates.
- `World` — the world at one tick: all entities, their space, the tick, and the transitions under way.
- `tick` — one step of the world; counts from 0.
- `Transition` — a kind of change: `arguments`, `precondition`, `duration_of`, `effect`.
- `Env` — the engine: steps a state under a list of transitions.
- `Applied` — one transition applied on a tick, with what it made; the run's events are these.
- `Location` — a place in space where an entity may stand.
- `Pose` — a location and a facing.
- `Grid` — the space of cells.
- `Cell` — an `(x, y)` location of the grid; only space, generation and the renderer know cells.

## household

- `kind` — the category of an entity: `outdoors`, `house`, `room`, `asset`, `part`, `item`, `agent`.
- `relation` — the one link an entity hangs off: `part_of` its holder, `on` a part, or `in` its place.
- `HouseWorld` — the household world: entities, the house grid and the catalog.
- `Key` — the name of a predicate with its value when an entity does not hold it: a `Property` or a `State`.
- `Property` — a predicate the catalog gives a type, what it can do (`burnable: 20`) or what it is (`food`); transitions only read it.
- `State` — a predicate transitions change: a flag holds while the entity has it (`dirty`), others carry a value (`liquid: water`).
- `switchable` — has a switch; `powered` holds while it is on.
- view — a class that reads an entity or a place through the world and keeps nothing: `Object`, `Agent`, `Room`.
- `Object` — the view of any physical entity: an asset, an item, a part or an agent.
- `asset` — furniture, doors included; it stands on its cells and has parts.
- `item` — a movable object; it lies on a part, in hands, or on the floor.
- `part` — a place on an asset, item or agent where items lie: a shelf, a drawer, hands.
- `holder` — what an object rests on or in.
- `lid` — the part that opens its holder; an object without parts that opens is its own lid (a drawer, a door).
- `owners` — the people an object belongs to: a `<name>'s` predicate for each.
- `Place` — a massless region: `Outdoors` (with the clock), `House`, `Room`.
- `Agent` — an object that acts: holds with its hands, reaches, sees and hears.
- `present` — an agent on stage; off stage it takes no part in what happens.
- `shape` — cells laid before an agent's pose: `rect WxD`, `cone N`, `disc R` or `cells a,s …`.
- `extent` — how far a sense or a sound carries in rooms: `room`, `next_room`, `house`; a transition's sound carries its `loudness`.
- `reach` — the shape an agent touches with; its cells from a pose are its zone.
- `sight` — the shape or extent an agent sees; a shape is seen along rays nothing opaque breaks.
- `Action` — what an agent does: its `action` predicate and the `action-<field>` ones.
- `ActionResult` — what came of an action: running, succeeded, or failed with a reason.
- `time` — house time: the outdoors' `time` predicate in seconds, moved by the `Clock` transition.
- `Doorway` — a gap in the walls; a door asset hangs in it, or it stays an open span.
- `Catalog` — every asset, item and part type, and the stock a house keeps.
- `type` — a catalog type; a `compound name` puts modifiers before it: `fiction_book_shelf`.
- `Definition` — what a type is: properties, variants, parts, and the predicates it starts with.
- `SceneConfig` — one scene: its house plan, room types, agents, personas and catalog.
- `ActionTransition` — a transition an agent's action starts: carried out at once, or worked at for its `duration` while the agent keeps it; it needs the named entities in reach unless it `touches` nothing.
- `Finish` — the transition that drops an agent's action once no work on it is under way.
- `station` — a part an agent takes up in a posture: a chair, a bed.
- `HouseholdEnv` — steps the house with the agents' actions under the given transitions.

## generation

- `Generator` — lays out the house, furnishes it, stocks it and checks every asset is reachable.
- `Layout` — places and walls the rooms.
- `Furnisher` — stands each room's assets.
- `Plot` — a room as the furnisher sees it: a floor rectangle with walls.
- `placer` — stands one bucket of assets: along walls, freestanding, hanging, or by a host.
- `host` — the asset another stands by or over: a table for its chair (`host_types`).
- `Demand` — one declared item to stock, with what it contains.

## scenarios

- `Scenario` — a routine or task: the actors it casts, the props it stages, and its episodes in order.
- `Episode` — one phase of a scenario: when it may start, the next step for each actor, and when it is done.
- `Actor` — an actor slot: the traits its agent carries, and the person it is when the slot names one.
- `Prop` — what a scenario needs staged: a type, where it stands, the states it holds and lacks.
- `trace` — the events since an episode began, until the next phase of its pass starts; what an episode remembers.
- `previous` — the phase of the pass before an episode; what it chose is read there.
- `Cast` — creates the scene's people and casts them into the scenarios' actor slots.
- `PropMaster` — provides every thing staging needs: the assets scenarios order before the layout, each person's belongings, and the objects each run's props are bound to.
- `ScenarioRun` — one scenario bound to its cast and props, and how far it has got.
- `Intent` — a goal an agent pursues over many ticks; it shares its verb with the action that completes it, `go_to` aside.
- `Director` — runs the episodes the scheduler admits and lets everybody else follow their agenda.
- `Scheduler` — admits the next episode: cast free, ready, off cooldown, not reserved.
- `Navigator` — walks an agent to a target's stances along a committed route.
- `stance` — a pose from which an agent reaches a target.
- `origin` — the scenario or persona a staged object came from.
