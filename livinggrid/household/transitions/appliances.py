"""Appliances that run a cycle on their own once loaded and switched on."""

from __future__ import annotations

from livinggrid.core.world import Entity, Transition
from ..model.house import HouseWorld
from ..model.graph import ASSET, ITEM
from ..model.keys import Property
from ..model.objects import LOCKED
from .cleaning import DIRTY
from .liquids import LIQUID, SOIL, WATERABLE
from .switches import POWERED


DETERGENT_DOSE = Property("detergent-dose")
WASH_SECONDS = 2 * 60 * 60
PRINT_SECONDS = 60


def _appliances(state: HouseWorld, predicate: str) -> list[Entity]:
    return [asset for asset in state.of(ASSET) if predicate in asset.predicates]


def _shut_and_on(state: HouseWorld, appliance: Entity) -> bool:
    """Whether an appliance's lid is shut and its power on."""
    return state.object(appliance.id).closed and POWERED.has(appliance)


def _locked(state: HouseWorld, appliance: Entity) -> bool:
    return LOCKED.has(state.object(appliance.id).bearer(LOCKED))


def _lock(state: HouseWorld, appliance: Entity, locked: bool) -> None:
    lid = state.object(appliance.id).bearer(LOCKED)
    if locked:
        LOCKED.set(lid)
    else:
        LOCKED.drop(lid)


class DishwasherStart(Transition):
    """A shut, powered `wash-appliance` locks its lid and starts washing."""

    name = "dishwasher_start"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(washer.id,) for washer in _appliances(state, "wash-appliance")]

    def precondition(self, state: HouseWorld, washer_id: int) -> bool:
        washer = state.entities[washer_id]
        return _shut_and_on(state, washer) and not _locked(state, washer)

    def effect(self, state: HouseWorld, washer_id: int) -> None:
        _lock(state, state.entities[washer_id], True)


class DishwasherCycle(Transition):
    """A locked, powered `wash-appliance` washes for two hours, cleans its contents, unlocks and switches off."""

    name = "dishwasher_cycle"
    duration = WASH_SECONDS

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(washer.id,) for washer in _appliances(state, "wash-appliance")]

    def precondition(self, state: HouseWorld, washer_id: int) -> bool:
        washer = state.entities[washer_id]
        return _shut_and_on(state, washer) and _locked(state, washer)

    def effect(self, state: HouseWorld, washer_id: int) -> None:
        washer = state.entities[washer_id]
        for item in state.object(washer_id).contents:
            if DIRTY.has(item):
                DIRTY.drop(item)
        _lock(state, washer, False)
        POWERED.drop(washer)


def _load(state: HouseWorld, washer_id: int) -> tuple[list[Entity], list[Entity]]:
    """What is in a washing machine's drum: the laundry, and the detergent doses."""
    drum = state.object(washer_id).contents
    return [item for item in drum if not DETERGENT_DOSE.has(item)], [item for item in drum if DETERGENT_DOSE.has(item)]


class LaundryStart(Transition):
    """A shut, powered `laundry-appliance` with a dirty load and a detergent dose locks its lid and starts washing."""

    name = "laundry_start"

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(washer.id,) for washer in _appliances(state, "laundry-appliance")]

    def precondition(self, state: HouseWorld, washer_id: int) -> bool:
        washer = state.entities[washer_id]
        load, doses = _load(state, washer_id)
        dirty = any(DIRTY.has(item) for item in load)
        return _shut_and_on(state, washer) and not _locked(state, washer) and bool(doses) and dirty

    def effect(self, state: HouseWorld, washer_id: int) -> None:
        _lock(state, state.entities[washer_id], True)


class LaundryCycle(Transition):
    """A locked, powered `laundry-appliance` washes for two hours, cleans its load, uses its detergent up, unlocks and switches off."""

    name = "laundry_cycle"
    duration = WASH_SECONDS

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(washer.id,) for washer in _appliances(state, "laundry-appliance")]

    def precondition(self, state: HouseWorld, washer_id: int) -> bool:
        washer = state.entities[washer_id]
        return _shut_and_on(state, washer) and _locked(state, washer)

    def effect(self, state: HouseWorld, washer_id: int) -> None:
        washer = state.entities[washer_id]
        load, doses = _load(state, washer_id)
        for item in load:
            if DIRTY.has(item):
                DIRTY.drop(item)
        for dose in doses:
            state.remove(dose.id)
        _lock(state, washer, False)
        POWERED.drop(washer)


def feed_sheet(state: HouseWorld, printer_id: int) -> int | None:
    """The next sheet of paper waiting in an appliance's paper feed."""
    feed_id = state.object(printer_id).part_with("paper-feed")
    sheets = state.kids(feed_id, ITEM) if feed_id is not None else ()
    return next((sheet.id for sheet in sheets if sheet.name == "paper"), None)


class PrintCycle(Transition):
    """A powered `print-appliance` with paper in its feed moves one sheet to its tray in a minute, then switches off.

    The page that comes out is a sheet that was in the feed, so the stock runs down.
    """

    name = "print_cycle"
    duration = PRINT_SECONDS

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(printer.id,) for printer in _appliances(state, "print-appliance")]

    def precondition(self, state: HouseWorld, printer_id: int) -> bool:
        printer = state.entities[printer_id]
        ready = feed_sheet(state, printer_id) is not None and state.object(printer_id).part_with("print-tray") is not None
        return POWERED.has(printer) and ready

    def effect(self, state: HouseWorld, printer_id: int) -> None:
        state.move(feed_sheet(state, printer_id), state.object(printer_id).part_with("print-tray"))
        POWERED.drop(state.entities[printer_id])


class SoilDrying(Transition):
    """Moist soil of a `waterable` item dries out again half an hour after watering."""

    name = "soil_drying"
    duration = 30 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if WATERABLE.has(item)]

    def precondition(self, state: HouseWorld, plant_id: int) -> bool:
        return SOIL.of(state.entities[plant_id]) == "moist"

    def effect(self, state: HouseWorld, plant_id: int) -> None:
        SOIL.set(state.entities[plant_id], "dry")


class HumidifierRun(Transition):
    """A powered humidifier empties its tank in an hour; switching it off forgets the progress."""

    name = "humidifier_running"
    duration = 60 * 60

    def arguments(self, state: HouseWorld) -> list[tuple[int]]:
        return [(item.id,) for item in state.of(ITEM) if item.name == "humidifier"]

    def precondition(self, state: HouseWorld, device_id: int) -> bool:
        device = state.entities[device_id]
        return POWERED.has(device) and LIQUID.has(device)

    def effect(self, state: HouseWorld, device_id: int) -> None:
        LIQUID.drop(state.entities[device_id])
