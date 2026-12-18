# Adding transitions

A transition is the reusable physical consequence of what an agent, an appliance or the house does. How the tick runs transitions and derives action results is described in the [household README](../livinggrid/household/README.md); the current transitions are listed in [transitions.md](../livinggrid/household/transitions.md).

## Principles

1. **Model the world, not the task.** An agent puts a teabag into a cup of water, and `Brewing` steeps it. Writing `brew(cup)` instead turns a cup into tea for one actor only. A world mechanic works for every actor and keeps the verb list short.

2. **One verb, one manipulation.** Verbs are what a body physically does: `pickup`, `pour`, `cut`, `rub`. Tasks such as making tea or washing up emerge from verbs and mechanics. A verb that names no visible gesture belongs to intents or episodes. Overload an existing verb before adding a synonym: `rub` scrubs a dish, washes a face and wipes a part. Add a verb only when the gesture is new.

3. **Real durations.** Declare seconds of the real action and convert them with `SECONDS_PER_TICK`. Ticks are never tuned by hand.

4. **Commitment is continuous.** Durative work survives only while the agent keeps the same action, or `wait`, and its precondition holds; anything else drops the progress.

5. **Choose the form by who is committed.**

   | Form | Use |
   |---|---|
   | `ActionTransition` | an action: carried out within one tick, or worked at for its `duration` while the agent keeps it; it reads its arguments from the agent's `Action` |
   | `Transition` with `duration` or `duration_of` | a process that runs with nobody present and completes once its condition has held long enough |
   | `Transition` with duration 0 | an immediate consequence of a configuration: soiling, starting a cycle |

   An appliance that *finishes* (a boil, a wash cycle) is a durative transition; one that merely stays on (a hob) is a `powered` state that someone switches off.

6. **Shared verbs split by physics.** When one verb covers unrelated physics, give each case its own transition with the same `verb`, as the four pours do. Their preconditions must exclude each other by what the target is.

7. **An activity is a verb too.** Being busy with something for a while (`use` with `activity: reading`) changes nothing else. An occupation with a physical result needs a mechanic of its own.

## Predicates

- **Name the mechanic.** Use a capability with a parameter where the result varies: `brewable: tea`, `cooks: fry`, `burnable: 20`. A new drink is then a catalog line, with no new code. A predicate that does not vary stays unary (`washable`).
- **Properties and states.** What never changes is a `Property`, and a compound-name modifier always becomes one (`red_mug`). What changes is a `State` (`dirty`, `fried`). `fried_egg` is therefore never a type.
- **A substance is not a piece.** A `loose` item is measured rather than counted. It moves only by pouring and scooping, and no hand takes it. Ask which of the two a new mechanic handles.
- **Shares, not counts.** A gesture asks for a `share` of what is there (`all`, `half`, `third`, `quarter`); the destination's capacity does not decide the amount.
- **Allow-list and clutter.** A part's `items` say what may go there and are checked on every placement. Its `clutter` only says how much rests there at generation. To leave an appliance empty, set `clutter: 0`; narrowing its allow-list would stop it from working.
- **Everywhere it fits.** A new predicate goes onto every catalog type it fits, beyond the one the transition was written for.

## The physical contract

Before writing code, state:
- the acting agent and the target;
- the properties and states required;
- the holding, containment and reach required;
- the duration and what interrupts it;
- the exact changes, including what it makes;
- what must leave the world unchanged.

A transition reads the world alone: no scenario, episode or score enters it.

## Steps

1. Put the mechanic's keys and transitions in one module under `household/transitions/`, beside the related ones, or in a new module.
2. List each transition in `household_transitions()`, in the group of the tick it belongs to.
3. Give an intent verb in `living/intents/intent.py` (`VERBS`) when episodes should reach the action by walking up to the target. `reach_and(verb)` covers the common case.
4. Add a row to [transitions.md](../livinggrid/household/transitions.md).
5. Write a feature test: build a world with `worlds.home()`, issue actions through `sim.run`, and assert on the applied transitions and states.
