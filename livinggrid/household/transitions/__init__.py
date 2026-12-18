"""The household domain's transitions: what agents do and what the house does by itself, in the order the tick fires them."""

from __future__ import annotations

from collections.abc import Sequence

from livinggrid.core.world import Applied, Transition

from ..model.agents import IN_ROOM
from ..model.house import HouseWorld
from .activity import ACTIVITIES, Activity, Inspect, Vacuum
from .appliances import DishwasherCycle, DishwasherStart, HumidifierRun, LaundryCycle, LaundryStart, PrintCycle, SoilDrying
from .clock import Clock
from .cleaning import Absorb, BrushDebris, Rub
from .food import Crack, Cut, Eat, Peel, Scoop, Slice, Sprinkle, Sweep
from .hands import Give, Pickup, Place
from .heat import Baking, Boiling, Brewing, Burn, Drift, Frying, Toasting
from .liquids import Coat, Drink, Fill, PourLoose, Transfer, Water
from .movement import MoveForward, Turn, Wait
from .posture import Occupy, Vacate
from .presence import Arrive, Leave
from .transition import Finish
from .switches import KeyedLock, OpenClose, SetPower
from .voice import Voice
from .wear import KitchenTimer, SoapDecay, Soiling

# How far each sound carries, by the transition that makes it; a package adding sounds of its own adds them here.
LOUDNESS = {"say": IN_ROOM, KitchenTimer.name: KitchenTimer.loudness}


def heard_by(state: HouseWorld, done: Applied) -> tuple[int, ...]:
    """The agents who hear an applied transition, standing where they stand now; the sound comes from its first argument."""
    loudness = LOUDNESS.get(done.name)
    cell = None if loudness is None else state.object(done.args[0]).cell
    if cell is None:
        return ()
    return tuple(state.outdoors.hearers(cell, loudness, done.args[0]))


def household_transitions(actions: Sequence[Transition] = (), world: Sequence[Transition] = ()) -> list[Transition]:
    """Actions carried out at once, then actions worked at over time and their end, then what the house does by itself.

    `actions` and `world` are a package's own transitions, run last in their group.
    """
    instant = [
        Wait(),
        Turn("turn_left"),
        Turn("turn_right"),
        MoveForward(),
        Occupy(),
        Vacate(),
        Arrive(),
        Leave(),
        Give(),
        SetPower(True),
        SetPower(False),
        KeyedLock("lock"),
        KeyedLock("unlock"),
        Voice("say", IN_ROOM, True),
        *actions,
    ]
    # Durative actions sharing one verb exclude each other by what the target is.
    durative = [
        *(Activity(name, seconds) for name, seconds in ACTIVITIES.items()),
        Absorb(),
        BrushDebris(),
        Eat(),
        Drink(),
        Crack(),
        Cut(),
        Fill(),
        Inspect(),
        OpenClose(opening=True),
        OpenClose(opening=False),
        Peel(),
        Pickup(),
        Place(),
        Coat(),
        PourLoose(),
        Transfer(),
        Water(),
        Rub(),
        Scoop(),
        Slice(),
        Sprinkle(),
        Sweep(),
        Vacuum(),
        Finish(),
    ]
    house = [
        Baking(),
        Boiling(),
        Brewing(),
        DishwasherStart(),
        DishwasherCycle(),
        Frying(),
        HumidifierRun(),
        LaundryStart(),
        LaundryCycle(),
        PrintCycle(),
        SoilDrying(),
        Toasting(),
        KitchenTimer(),
        SoapDecay(),
        Soiling(),
        Drift(),
        Burn(),
        Clock(),
        *world,
    ]
    return instant + durative + house
