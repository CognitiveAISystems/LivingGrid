# Adding a domain

`core` is the predicative system: entities with predicates, space, the tick and the transitions under way ([core README](../livinggrid/core/README.md)). A domain is added on top of it, like [`household`](../livinggrid/household/README.md), and consists of wrappers over that system: it names the predicates, the transitions that change them, and the views that read them.

## Principles

1. **The domain is data.** Every fact of the domain is a predicate of some entity, with a `bool`, `int` or `str` value, or is derived from predicates and space when it is asked. This covers structure too: what kind an entity is, what it belongs to, the domain's own time. Nothing outside the state keeps a fact of the domain, so a saved state is the whole world.

2. **Predicate names are declared once.** Each name the code reads or writes is a constant of the domain, defined in the module that writes it or in the one that mainly reads it. How names are grouped, for example into catalog abilities and changing states, is the domain's choice, made once and kept for every name.

3. **Wrappers keep nothing.** A view over an entity, a place or the domain's time reads the state on every call and holds no copy of it. An index is allowed as a cache built from predicates that cannot drift from them. A view earns its class when it answers several questions about one entity; a single question is a function.

4. **Transitions are the only writers.** Every change, whether an agent's action or something the world does by itself, is a transition: its arguments, its precondition, its duration and its effect. A transition starts only from its arguments and precondition; nothing outside sets what is under way. A mechanic is one module holding its predicate names and its transitions, so adding a mechanic means adding a module.

5. **Events are the applied transitions.** The step returns what was applied, with its arguments and what it made, and that trace is all an observer sees of what happened. A mechanic adds no observer code; whatever needs to know reads the trace or the state.

6. **Layers above read through the domain.** A layer built on the domain, such as scenarios, reads predicates and views and keeps its own state in itself. Its plans and memory never become predicates of the world, so what the domain shows stays what the world is.

## Examples

`examples/` holds two toy domains on the core alone. In `crafting.py` an agent follows a text instruction, to build a square of stone, which a goal-check function verifies; it sees a 9x7 window around itself. In `squad.py` each ally sees three cells around itself: a scout reports the enemy by a message to the squad, marines fire, zerglings bite and a medivac heals. `common.py` holds what both share: the action as predicates, a step on the grid, the walk to a goal, and the view as text. Each runs with `python examples/<name>.py` and prints its final observation.
