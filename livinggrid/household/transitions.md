# Transitions

Every transition of the household, by module. The tick runs them in the order of `household_transitions()`: instant actions, then durative actions, then the world. **Verb** is the action that starts it; **s** is its duration in seconds, where ★ means it depends on the arguments. An action fails while the agent is `fallen`, except where marked †. A benchmark adds transitions of its own through `household_transitions(actions, world)`; those are listed in its own package.

## Agents

| Transition | Verb | s | Effect |
|---|---|---|---|
| `Wait` † | `wait` | 0 | nothing; it keeps durative work running |
| `Turn` | `turn_left`, `turn_right` | 0 | turn a quarter |
| `MoveForward` | `move_forward` | 0 | step ahead onto a free cell with no agent on it; leave a station |
| `Occupy` / `Vacate` | `occupy`, `vacate` | 0 | take the nearest free cell of a reachable `station` part, or step off it onto free ground beside it |
| `Arrive` / `Leave` | `arrive`, `leave` | 0 | come on stage at the first free interior cell of a room, or go off stage |
| `Voice` † | `say` | 0 | carry `text` through the room |
| `Give` | `give` | 0 | pass a held item to a reachable agent with a free hand |
| `Pickup` | `pickup` | 20 | take a reachable item into a free hand; loose substances, spills and shards excluded |
| `Place` | `place` | 3 | put a held item on a part, a holder, or a free floor cell in front |
| `SetPower` | `turn_on`, `turn_off` | 0 | toggle `powered` on a `switchable` object that is not locked mid-cycle |
| `OpenClose` | `open`, `close` | 5 | toggle `open` on an unlocked lid; a `hand-operated` one needs a free hand |
| `KeyedLock` | `lock`, `unlock` | 0 | toggle `locked` on a `keyed-lock` with the matching `key_id` in hand; locking needs it shut |
| `Finish` | — | 0 | drop the agent's action once no work on it is under way |

## Occupations (`activity.py`)

| Transition | Verb | s | Effect |
|---|---|---|---|
| `Activity` | `use` | ★ | occupy the agent with an object whose `activity` names it, and change nothing else. Durations: binning 240, brushing 120, shopping 1200, showering 600, soldering 600, reading/sketching/knitting 1200, studying/playing/discussing 1800, watching 2700, sleeping 21600 |
| `Inspect` | `inspect` | 5 | examine an item; the reading is its `label` |
| `Vacuum` | `vacuum` | 60 | work the room the agent stands in with a powered `vacuum-tool` in hand |

## Food (`food.py`)

| Transition | Verb | s | Effect |
|---|---|---|---|
| `Cut` | `cut` | 30 | halve a whole `cuttable` item with a `cut-tool` in hand |
| `Slice` | `slice` | 40 | split a `sliceable: n` item into n `sliced` pieces |
| `Peel` | `peel` | 20 | set `peeled` with a `peel-tool` in hand |
| `Crack` | `crack` | 10 | break a held `crackable` item onto a part: `cracked` contents there, an `egg-shell` in hand |
| `Sprinkle` | `sprinkle` | 10 | set `sprinkled: <substance>` on every `seasonable` item on a part, from a held `seasoning` |
| `Sweep` | `sweep` | 15 | move a `share` of the pieces on one part to another that takes them, optionally of one `item_type` |
| `Scoop` | `scoop` | 15 | serve one helping from a `loose` mass with `portions`, using a `scoop-tool`; the mass goes when empty |
| `Eat` | `eat` | 90 | consume an `edible` item that is not `burned` |

## Liquids (`liquids.py`)

| Transition | Verb | s | Effect |
|---|---|---|---|
| `Fill` | `fill` | 15 | fill the held empty `liquid-container` from a running `source`, taking its temperature |
| `Transfer` | `pour` | 10 | pour the held liquid into an empty vessel; heat and `boiled` go with it |
| `Water` | `pour` | 10 | empty held water onto a dry `waterable` item, making its `soil` moist |
| `Coat` | `pour` | 10 | set `coated: <substance>` on a `coatable` item from a held `source`, which is not used up |
| `PourLoose` | `pour` | 10 | tip the `loose` contents of a held open pack onto a part that takes them |
| `Drink` | `drink` | 60 | empty a liquid container; a `washable` one becomes `dirty` |

## Cleaning (`cleaning.py`)

| Transition | Verb | s | Effect |
|---|---|---|---|
| `Rub` | `rub` | 40 | with a soaped `scrub-tool`, drop `dirty` and `coated` from a `washable` item or a part; washing an agent leaves no state |
| `Absorb` | `rub` | 40 | remove a `spill` with an `absorbent-tool` in hand |
| `BrushDebris` | `sweep` | 10 | brush `sharp-debris` onto a collecting part with a `brush-tool` |

## Heat and cooking (`heat.py`)

Temperature takes the levels `frozen`, `cold`, `room` and `hot`. An object drifts toward its surroundings:
- `hot` in a lit heater, or for a powered `heat-source`;
- `cold` or `frozen` inside a `cold-source`;
- `room` elsewhere.

Cookware parts declare how they cook with `cooks: fry | bake | boil`.

| Transition | s | Effect |
|---|---|---|
| `Drift` | ★ | step a `heatable` item one level toward its surroundings: 2 h frozen↔cold, 10 min cold↔room and room↔hot |
| `Boiling` | 180 or ★ | boil the liquid in a hot or powered `self-heating` vessel that no one holds. `boilable: m` food in it takes m minutes, drinks the water, and becomes `edible` with `portions`. A kettle switches itself off |
| `Frying` | 300 | cook the `fryable` food in a hot, oiled pan (shelled food once `cracked`); uses the oil |
| `Baking` | ★ | bake the food on a tray in a shut, lit oven for the longest `bakeable: m` on it |
| `Toasting` | 180 | toast the `sliced` `toastable` bread in a powered toaster, which then switches off |
| `Brewing` | 180 | turn water into `brewable: <liquid>` from an unused ingredient in the vessel |
| `Burn` | ★ | set `burned` on `burnable: m` food left hot in a lit heater for m minutes |

## Appliances (`appliances.py`)

| Transition | s | Effect |
|---|---|---|
| `DishwasherStart` | 0 | lock a shut, powered `wash-appliance` |
| `DishwasherCycle` | 7200 | clean its contents, unlock it, switch it off |
| `LaundryStart` | 0 | lock a shut, powered `laundry-appliance` holding a dirty load and a `detergent-dose` |
| `LaundryCycle` | 7200 | clean the load, use up the dose, unlock, switch off |
| `PrintCycle` | 60 | move a sheet from a powered printer's `paper-feed` to its `print-tray`, then switch off |
| `HumidifierRun` | 3600 | empty a powered humidifier's tank |
| `SoilDrying` | 1800 | moist `soil` dries |

## Wear and timers (`wear.py`)

| Transition | s | Effect |
|---|---|---|
| `SoapDecay` | 600 | a soap coating wears off |
| `Soiling` | 0 | a clean `washable` dish holding cooked food becomes `dirty` |
| `KitchenTimer` | 0 | a timer rings at its `rings-at` house time; heard in the next rooms |

## Clock (`clock.py`)

| Transition | s | Effect |
|---|---|---|
| `Clock` | 0 | advance the outdoors' `time` by one second |
