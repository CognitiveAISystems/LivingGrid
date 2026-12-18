"""Printing: fetch a page from the printer room and carry it back to the desk.

The appliance does the printing on its own clock and switches itself off when
the page lands in the tray, so the actor only powers it up, waits, and collects.
"""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import ASSET, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.appliances import feed_sheet
from livinggrid.household.transitions.switches import POWERED

from livinggrid.living.episode import Episode, Priority
from livinggrid.living.intents import Intent
from livinggrid.living.persona import find_target_id
from livinggrid.living.scenario import Actor, Prop, Scenario
from livinggrid.living.queries import item_at_asset

PRINTER_ROOMS = ("printer-room",)
SHEET_COUNT = 3


class PrintingEpisode(Episode):
    name = "printing"
    WINDOW: ClassVar[tuple[time, time]] = (time(10), time(16))
    # A print job is a minute; the rest is the walk out to the printer room and
    # back across the floor to the desk.
    timeout = 1_200
    priority = Priority.CHORE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._desk: int | None = None
        self._page: int | None = None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        self._desk = find_target_id(state, self._agent_id, asset_type="desk")
        # The cycle moves the next sheet in the feed, so the page is known before it prints.
        self._page = feed_sheet(state, self._prop("printer"))

    def _printer(self, state: HouseWorld) -> Entity:
        entity = state.entities.get(self._prop("printer"))
        if kind(entity) != ASSET:
            raise RuntimeError("printing required printer is missing")
        return entity

    def ready(self, state: HouseWorld) -> bool:
        # An empty feed must leave the routine unarmed rather than time out at
        # the machine: staging never refills it.
        return super().ready(state) and feed_sheet(state, self._prop("printer")) is not None

    def _printed(self) -> bool:
        """Whether the printer has run its cycle since the episode began."""
        return any(event.name == "print_cycle" and event.args == (self._prop("printer"),) for event in self.trace)

    def done(self, state: HouseWorld) -> bool:
        return (
            self._printed()
            and self._desk is not None
            and item_at_asset(state, self._page, self._desk)
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        printer_id = self._prop("printer")
        printer = self._printer(state)

        if not self._printed():
            if not state.agent(agent_id).faces(printer_id):
                return Intent("go_to", target=printer_id)
            if state.object(printer.id).is_open:
                return Intent("close", target=printer_id)
            if not POWERED.has(printer):
                return Intent("turn_on", target=printer_id)
            # The cycle powers the machine down again as the page drops.
            return Action("wait")

        if self._desk is None:
            return None
        if self._page not in state.agent(agent_id).held:
            if item_at_asset(state, self._page, self._desk):
                return None
            return Intent("pickup", target=self._page)
        if not state.agent(agent_id).faces(self._desk):
            return Intent("go_to", target=self._desk)
        return Action(
            "place",
            target=self._page,
            position=self._desk,
        )


class PrintingScenario(Scenario):
    name = "printing"
    description = (
        "An employee walks to the printer room, prints a page, and carries it "
        "back to their own desk."
    )
    scenes = ("office",)
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (5_400,)
    props = (
        Prop(
            key="printer",
            kind="asset",
            type="printer",
            rooms=PRINTER_ROOMS,
            policy="require",
            part_item_type="paper",
        ),
        # Stocked into the bound printer's own feed: paper loaded into some
        # other machine down the row would never come out of this one.
        Prop(
            key="paper",
            types=("paper",),
            count=SHEET_COUNT,
            stowable_in="printer",
        ),
    )
    episodes = (PrintingEpisode,)
