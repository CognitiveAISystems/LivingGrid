# scenarios

The people of a scene and their routines, over [`household`](../household/README.md). `LivingGrid` (`env.py`) is a `HouseholdEnv` whose agents, apart from those controlled from outside, are run by a `Director`. This layer reads the house and writes to it only while staging; its plans and memory live in its own objects and never become predicates. The routines are listed in [routines.md](../scenarios/routines.md), and how one is added is set out in [Adding routines](../../docs/adding-routines.md).

## Declarations

- **Scenario.** A `Scenario` is declarative data:
  - `actors`: the actor slots (`Actor`), each with the traits its agent must carry and optionally a person's name;
  - `props`: what must exist in the scene (`Prop`);
  - `episodes`: the episode factories, in order;
  - `gaps`: the cooldowns between episodes, in ticks;
  - `repeats`: how many passes it runs; a negative value loops forever, and such a scenario is a routine;
  - `scenes`: the domain or scene labels it runs in.
- **Prop.** A `Prop` describes an item or an asset by type or acceptable `types`, `properties`, `states` and `lacks`. Where it lies is given by `rooms`, `assets`, `part_types`, `inside`, `stowable_in`, `fits_in` and `floor_near`; who owns it by `owner` or `owner_role`. Its `policy` is `require`, `reuse_or_spawn` or `always_spawn`.
- **Episode.** An `Episode` is one phase of a scenario, written as a state machine over the world:
  - `ready(state)` gates its start (by default every actor is present and the time is within `WINDOW`);
  - `on_start` chooses its bindings;
  - `action(state, agent_id)` returns an `Action`, an `Intent`, `BACKGROUND` or `None` for each tick;
  - `done(state)` observes the outcome.

  Its memory is `trace`, the events since it started, which `did` and `first` query. It ends at `done` or once `timeout` ticks have passed, and its trace runs on until the next phase of the pass starts. A phase reads what the one before it chose through `previous`.

## Staging

`LivingGrid.reset(seed, scenarios)` stages the scene once, in this order:

1. `draw_assets`, then `PropMaster.order`. Asset props that spawn are added to the room counts, so the layout sizes the rooms for them.
2. `Generator.generate` builds the house (see [generation](../generation/README.md)).
3. `Cast.populate` creates the configured agents in their starting rooms and attaches personas, with their traits, to the people among them. A persona with presence hours starts off stage.
4. `PropMaster.equip` gives each person the assets their schedule names, claimed in their name, and their personal items.
5. `Cast.assign` builds the pool of scenarios: those given, plus the routines of the scene's domain (`SCENARIO_REGISTRY`). Each slot gets its eligible agents; an agent controlled from outside is eligible only for a slot that names it, which is how a benchmark casts its robot. A routine whose only slot owns its props is *personal* and gets one run per eligible person; any other run is cast least-loaded first. A slot that names a person nobody matches spawns that person off stage, and only this scenario casts them. A registered routine with no matching agent is left out.
6. `PropMaster.stage` binds each run's props in declaration order:
   - an asset prop binds an existing asset (`Assets.bind`);
   - an item prop reuses a matching item or spawns one on an allow-listed part (`Items.ensure`), inside its container (`stow`), or on the floor near an anchor (`floor`);
   - a `same_room_as` group is bound jointly against one room;
   - every staged object's origin is recorded in `LivingGrid.origins`.

   An unsatisfiable declaration raises `SceneGenerationError` and the scene is reseeded; a malformed one raises `ValueError`.
7. Each run starts its first pass (`ScenarioRun.new_pass`), and the `Director` is created.

## The tick

`LivingGrid.step(actions)` takes an `Action`, an `Intent` or `None` for each controlled agent:

1. The Director adds an action for every other agent (`npc_actions`):
   - an agent in an active episode gets the episode's choice;
   - a present agent with a held item first puts it away;
   - otherwise the agent follows its persona's agenda (`AgendaController`), walking to the asset its current schedule block names.
2. Each `Intent` is resolved into this tick's `Action` by its verb in `VERBS`, or ends with a result.
3. `HouseholdEnv.step` runs the transitions.
4. The applied transitions other than `clock` and `finish` are the tick's events; who heard one is asked of `heard_by` on the same tick. Things made from a staged object inherit its origin.
5. `Director.update` appends the events to the active episodes' traces, ends the finished episodes, and asks the scheduler to start more.

An intent stays `running` while its steps succeed, and also when another agent blocks its path, since the navigator gives way on the next tick.

## Director and scheduler

The `Director` runs each episode through its lifecycle:
- start: set `started_at`, clear the `trace`, call `on_start`;
- update each tick: latch `done_tick` the first tick `done` holds;
- finish: record `last_finished` per actor and advance the run. After the last episode the run starts a new pass while it loops or has `runs_left`.

It reports each stage through its hooks `on_start`, `on_update` and `on_finish`. Benchmarks measure through these hooks; this package counts nothing.

`OpportunisticScheduler` admits at most one episode per tick. Each run's next episode passes six tests, in order. A failure is reported through `on_block(scenario, reason)`:

| Test | Reason |
|---|---|
| the cast is available. Unowned slots are recast at the start of a pass from free, fitting agents, the least used first; within a pass the cast stands | `no_actor` |
| `ready` holds | `not_ready` |
| its actors are free (busy, or less than 5 minutes since their last episode, means not free) | `no_actor` |
| its `required_stations` are not taken | `station` |
| its scenario's gap has passed, per actor or shared | `gap` |
| it does not run into a `reservation_window` held by a higher-`priority` episode wanting the same actors or stations | `reserved` |

Of the candidates, the one with the highest priority wins; ties are broken randomly. Two runs of the same scenario never overlap.

## Intents and navigation

An `Intent` is a goal pursued over many ticks. Its verb in `VERBS` maps the state to an `IntentStep(action, terminal)` or to a final `ActionResult`. Preparatory steps are non-terminal: walking, opening the containers around a target from the outside in, freeing a hand. The intent succeeds when its terminal step does.

The `Navigator` walks an agent to the stances of its target, the poses from which the agent reaches it:
- **Route.** A* over poses, with turns and steps costing one and the distance transform as heuristic. A shut door on the route is walkable, and `step_onto` opens it.
- **Commitment.** The route is kept until the geometry along it changes or the agent leaves it.
- **Right of way.** When another agent stands on the next cell, the agent with the lower id keeps its way. The other routes around, or steps aside when there is no way round. A blocker that has not moved after one tick is walked around.

`save()` returns the household bundle together with the Director, the controlled agents, the origins and the RNG state; `restore` continues the run from it.
