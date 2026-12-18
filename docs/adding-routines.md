# Adding routines

A routine is a looping scenario of everyday life, on top of the agenda every persona follows. Routines bring objects into the world and give the residents behaviour, so they must stay close to how the episode really happens: the objects really involved, the order of steps a person follows, the time of day and the real duration. How scenarios are declared, staged and scheduled is described in the [scenarios README](../livinggrid/living/README.md).

## Principles

- **An episode is a state machine over the world.** `action` reads the props and the agent, decides which phase the episode is in, and returns that phase's step. The phase is read back from the world and never stored in the episode.
- **Intents over primitive actions.** An intent is re-resolved against the live world every tick, so a moved target or a blocked path does not break the episode. A missing intent becomes a verb in `living/intents/intent.py` rather than a sequence spelled out in the episode.
- **Missing physics is a transition.** When a routine needs a mechanic that does not exist, add a reusable transition ([Adding transitions](adding-transitions.md)), never a scenario shortcut. A missing object becomes a catalog type. Discuss new types and transitions with the user first.
- **Declared props, exact bindings.**
  - Items a routine needs are its `props`; `inventory.yaml` holds only what exists independently of scenarios.
  - Read entities from `ctx.props` or `prop_candidates`, and never by reselecting by type.
  - Never write the state to make a step succeed.
- **Affordance over type.** Prefer `properties` (what the prop is needed for) with a list of acceptable `types`. Staging keeps the types the scene can host, so one declaration serves every domain.
- **Co-location is staged.** Two assets that must share a room are declared with `same_room_as`. The episode never re-tests it, since a room comparison in `ready` can never change.
- **`done` observes an outcome.** It must see a physical result or an event produced after the episode started. A missing target, an absent actor or an old event is not success. Prefer an event to a state flag. Add a durable state only when the fact stays true and someone else reads it: a mug stays `dirty` until washed, while a washed face is only an event.
- **A timeout that fits.** `timeout` covers the slowest physical step. The Director ends an episode at its timeout, which frees a stuck actor; a budget shorter than the work turns every run into a silent timeout.
- **Finite props bound recurrence.** Stage the whole supply at once (`count` teabags), choose the unit still there in `on_start`, and gate `ready` on one being left. Staging runs once and nothing refills. A supply too large for the house stands on the outdoor `shop-shelf`. Queries of what the household has count only items inside rooms (`at_home` in `living/queries.py`).
- **Ownership fixes the cast.** `owner_role` binds its slot's person to the run for good; every other slot is recast each pass and rotates through the household. A routine whose only slot owns its props is staged once per person, so write it as one person's habit.
- **Residents only.** Ambient routines cast human actors and never reserve the robot.
- **Reachable stations.** Treat furniture as usable only when its station is within reach of the work target; otherwise stand to work.
- **Shared helpers.** Before writing a helper, check `living/queries.py` and the household views. A helper used by more than one routine moves there; a single-use one stays private.

## Steps

1. Read an existing routine with similar logic and follow its structure.
2. Declare the `Scenario`: `scenes`, `actors`, `props`, `episodes`, `gaps`, and `repeats = -1`.
3. Implement each episode: `action`, `done`, `WINDOW`, `timeout`, and `priority` or `reservation_window` when it must not be crowded out.
4. Add the intent verbs, transitions and shared queries it needs.
5. Register it in `SCENARIO_REGISTRY` (`scenarios/__init__.py`) under its `Scenario.name`.
6. Add a row to [routines.md](../livinggrid/scenarios/routines.md).
7. Verify:
   - binding from more than one seed;
   - unavailable targets;
   - coexistence with other routines;
   - completion without writing the state.

   `pytest tests/test_full_day.py` lives a day in each scene and requires every routine recorded in `tests/baseline_routines.json` to succeed again. `python tests/test_full_day.py` records a new routine there.
