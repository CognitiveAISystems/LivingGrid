# core

`core` is the domain-free part of LivingGrid: a predicative world (`world`) and the space its entities stand in (`space`). Neither knows any household word; a domain such as [`household`](../household/README.md) is built on top of them. How a domain is added is set out in [Adding a domain](../../docs/adding-domain.md).

## The predicative world

We describe the world as a discrete dynamical system $(S, \mathcal{T})$ of states and transitions, advanced one tick at a time.

**World.** A state $s_t \in S$ of the world (`World`) is the tuple of:
- the entities by id;
- the space they stand in;
- the tick $t$;
- the transitions under way.

An entity (`Entity`) has an integer `id`, a `name`, and a dictionary of `predicates` whose values are `bool`, `int` or `str`. The predicates are the whole of what is known about it; `core` assigns them no meaning. `World.add` creates an entity under `next_id`, so an id is never reused and never falsy. `World.remove` deletes it together with every transition under way that names it.

**Transitions.** A transition (`Transition`) is a kind of change, given by four functions of the state:
- `arguments(s)` lists the argument tuples it may happen to now;
- `precondition(s, *args)` says whether it applies to one of them;
- `duration_of(s, *args)` is the number of ticks the precondition must hold first, `duration` by default;
- `effect(s, *args)` changes the state.

A transition of duration 0 is instantaneous; a longer one is *durative* and keeps the tick it began on in `s.transitions[name][args]`. Since that record is part of the state, work in progress is saved and restored with the world.

**The tick.** `Env(state, transitions)` holds an ordered list of transitions, and `Env.step` computes $s_{t+1}$ from $s_t$ by visiting them in that order:

1. Drop the work under way whose argument tuple is no longer listed by `arguments`.
2. For each listed tuple whose precondition fails, drop its work.
3. For each tuple whose precondition holds, start its work at the current tick if it was not under way.
4. Once $t - t_{\mathrm{start}} \ge$ `duration_of`, apply the effect, end the work, and record `Applied(tick, name, args, made)`. `made` holds the ids of the entities the effect created.
5. After the last transition, increment the tick.

Each transition sees the state its predecessors left, so the order of the list is the order of causation within a tick. The step returns the list of `Applied` records. That list is the trace of the tick: what an observer can know of what happened, beyond the state itself.

## Space

**Interface.** `BaseSpace` is what the world asks of space:
- where an entity stands: `place`, `lift`, `move`, `pose`, `locations`, `entities_at`;
- the geometry: `contains`, `neighbours`, `around`, `distance_to`, `poses`, `moves`.

A `Pose` is a location with a facing. An entity may cover one location or many; a piece of furniture covers its footprint. Only a space reads coordinates, so the world above it stays independent of geometry.

**Grid.** `Grid` implements the interface on a rectangle of square cells, `Cell = (x, y)`.
- Facings are numbered `0..3` for right, down, left and up, and `STEPS` gives the step each one takes.
- `moves` gives the three motions `turn_left`, `turn_right` and `move_forward`.
- `distance_to(goals)` is the Manhattan distance to the nearest goal. Past 32 goals it is computed once for the whole grid by a two-pass distance transform, forward then backward, so each lookup is constant time.

`Grid` keeps three indexes (pose, cells and occupants per cell), and each is a function of what was placed. Solid and opaque cells, rooms and walls belong to the household's grids, which extend this one.
