"""Evening shower: soap a sponge, stand under the shower, wash, step out."""

from __future__ import annotations

from datetime import time
from random import Random
from typing import ClassVar

from livinggrid.household.model.agents import OCCUPIES, PRESENT, Action
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .hygiene import BATHROOMS, HygieneEpisode

SHOWERING_ACTIVITY = "showering"
SHOWER_ITEMS = ("shampoo", "sponge")


class EveningShowerEpisode(HygieneEpisode):
    name = "evening_shower"
    WINDOW: ClassVar[tuple[time, time]] = (time(21), time(22, 45))
    ITEM_KEYS = SHOWER_ITEMS
    SOAP_KEY = "shampoo"
    SCRUB_KEY = "sponge"
    timeout = 1_800
    priority = Priority.CHORE

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._shower = None

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        super().on_start(state, rng)
        self._shower = self._prop("shower")

    def _showered(self, state: HouseWorld) -> bool:
        return self.did(SHOWERING_ACTIVITY)

    def done(self, state: HouseWorld) -> bool:
        agent = state.entities[self._agent_id]
        return (
            self._showered(state)
            and self._washed(state)
            and agent is not None
            and not OCCUPIES.has(agent)
            and self._kit_home(state)
        )

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        running = state.agent(agent_id).progress
        if running is not None and running.name == SHOWERING_ACTIVITY:
            return Action("wait")

        if not self._washed(state):
            # Soaping happens at the caddy, before stepping onto the tray: the
            # sponge has to stay put for the shampoo to be poured onto it. It
            # is then picked up before occupation; otherwise walking from the
            # tray to retrieve it immediately vacates the shower and loops.
            soaping = self._soap_step(state)
            if soaping is not None:
                return soaping
            if not self._showered(state):
                if self._held_key(state) != self.SCRUB_KEY:
                    return Intent("pickup", target=self._items[self.SCRUB_KEY])
                if not OCCUPIES.has(agent):
                    return Intent("occupy", target=self._shower)
                return Intent("use", target=self._shower)
            return self._rub_step(state)

        if OCCUPIES.has(agent):
            return Intent("vacate")
        return self._restore_step(state)


class EveningShowerScenario(Scenario):
    name = "evening_shower"
    description = "Someone showers, soaping a sponge and washing before stepping out."
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (12 * 3_600,)
    props = (
        Prop(
            key="shower",
            kind="asset",
            type="shower",
            rooms=BATHROOMS,
            policy="require",
        ),
        *tuple(
            Prop(key=item_type, type=item_type, rooms=BATHROOMS, assets=("shower",))
            for item_type in SHOWER_ITEMS
        ),
    )
    episodes = (EveningShowerEpisode,)
