# LivingGrid

LivingGrid is a persistent household simulator: a world of predicates placed on
a grid, furnished as a home or an office, and lived in by people who follow
daily routines. One tick is one second. A robot and the simulated residents
issue the same commands and are bound by the same rules.

## Install

LivingGrid requires Python 3.12 or newer. From this checkout:

```bash
uv sync
```

## Minimal example

```python
from livinggrid import ASSET, Action, Intent, LivingGrid

env = LivingGrid("simple")
state = env.reset(seed=42, controlled=["robot"])
robot = next(iter(env.controlled))

env.step({robot: Action("wait")})
fridge = next(asset for asset in state.of(ASSET) if asset.name == "fridge")
while env.step({robot: Intent("open", fridge.id)}).action_results[robot].status == "running":
    pass

print(state.outdoors.time, state.object(fridge.id).is_open)
```

Scene configurations are `simple`, `big`, `porch_big` and `office`. The same seed produces
the same scene and, under the same actions, the same day.

## Interface

A benchmark imports from `livinggrid` and, for pictures, from `livinggrid.renderer`; every other module is the simulator's own. `livinggrid/__init__.py` lists what that covers:
- **the run**: `LivingGrid` and its `StepResult`, the `Applied` transitions that are its events, the `Director` and its schedulers;
- **writing scenarios**: `Scenario`, `Actor`, `Prop`, `Episode`, `Action`, `Intent`, and the queries scripted people walk by (`nearest`, `stow_part`, `step_aside`, …);
- **reading the world**: `HouseWorld` with its views, the kinds, and the keys of the predicates benchmarks name.

The world is read and never written from outside: a benchmark narrows what it shows, and LivingGrid alone decides what is true.

## Layers

A module imports from its own layer and the layers below; `tests/test_layers.py` holds that order.

| Package | What it is |
|---|---|
| [`livinggrid.core`](livinggrid/core/README.md) | the domain-free predicative world and its space |
| [`livinggrid.household`](livinggrid/household/README.md) | the house: state, views, agents and their senses, catalog, [transitions](livinggrid/household/transitions.md) |
| [`livinggrid.generation`](livinggrid/generation/README.md) | builds a configured house: layout, furniture, stock |
| [`livinggrid.living`](livinggrid/living/README.md) | the people: staging, Director, scheduler, intents, [routines](livinggrid/scenarios/routines.md) |
| [`livinggrid.renderer`](livinggrid/renderer/README.md) | pictures of a scene |
| [`livinggrid.editor`](livinggrid/editor/README.md) | a window to draw a house by hand, which a `Generator` builds in place of the procedural one |

## Related simulators

- **MiniGrid and multigrid** shaped the code: a chain of environments extended
  by inheritance, a flat core with one file per concept, scene-building helpers
  shared by generation and tests, directions `0..3` for right, down, left, up,
  and the cells in front of a body as its reach. The grid itself is LivingGrid's
  own, because a cell here holds floor furniture, wall furniture, loose items
  and a body at once.
- **VirtualHome** has the same node: a class name with properties and states,
  with an action written as a precondition check followed by its changes.
  LivingGrid keeps both in one dictionary of predicates.
- **BEHAVIOR and OmniGibson** describe objects by abilities and object states
  and change them through transition rules; a transition with a duration is that
  rule for a process that finishes after its condition has held long enough.
- **AI2-THOR** uses the same object vocabulary (`openable`, receptacles,
  cooked and dirty states); a receptacle is a part here.
- **TextWorld** and **PDDL** keep facts and rules independent of space, which
  is `core.world`: a transition has arguments, a precondition and an
  effect, and a durative one an over-all condition held for its duration.
- **Overcooked-AI** orders a step the same way: agents act, then the
  environment's own effects run.

## Documentation

Each package's README describes how it works now. `docs/` holds the principles for extending it:

- [Adding a domain](docs/adding-domain.md)
- [Adding transitions](docs/adding-transitions.md)
- [Adding routines](docs/adding-routines.md)
- [Terms](docs/terms.md)

## Development

```bash
pytest tests -k "not full_day"   # feature tests, about twenty seconds
pytest tests/test_full_day.py    # a simulated day in every scene, about six minutes
```

Feature tests build a small world by hand (`tests/worlds.py`), issue commands
and assert on events and states. `tests/support.py` is the one test module that
touches the package's internals.
