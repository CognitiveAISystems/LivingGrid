"""Morning wash: brush your teeth at the basin, then wash your face."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.house import HouseWorld

from livinggrid.living.episode import Priority
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import Actor, Prop, Scenario
from .hygiene import BATHROOMS, HygieneEpisode

BRUSHING_ACTIVITY = "brushing"
WASH_ITEMS = ("toothbrush", "soap", "sponge")


class MorningRoutineEpisode(HygieneEpisode):
    name = "morning_routine"
    WINDOW: ClassVar[tuple[time, time]] = (time(7), time(9, 30))
    ITEM_KEYS = WASH_ITEMS
    SOAP_KEY = "soap"
    SCRUB_KEY = "sponge"
    timeout = 1_500
    # Getting up and washed is what the rest of the morning waits on.
    priority = Priority.BODY

    def _brushed(self, state: HouseWorld) -> bool:
        return self.did(BRUSHING_ACTIVITY)

    def done(self, state: HouseWorld) -> bool:
        return self._brushed(state) and self._washed(state) and self._kit_home(state)

    def action(self, state: HouseWorld, agent_id: int) -> Action | Intent | None:
        agent = state.entities[agent_id]
        if agent_id != self._agent_id or agent is None or not PRESENT.has(agent):
            return None
        running = state.agent(agent_id).progress
        if running is not None and running.name == BRUSHING_ACTIVITY:
            return Action("wait")
        if not self._brushed(state):
            return self._use_step(state, "toothbrush")
        if not self._washed(state):
            return self._soap_step(state) or self._rub_step(state)
        return self._restore_step(state)


class MorningRoutineScenario(Scenario):
    name = "morning_routine"
    description = "Someone brushes their teeth at the washbasin and washes their face."
    actors = (Actor((PRESENT,)),)
    repeats = -1
    gaps = (12 * 3_600,)
    # No sink asset among the props: nothing is occupied at a basin, and the
    # kit's own placement — on a sink, in a bathroom — is what puts the body
    # there.
    props = tuple(
        Prop(
            key=item_type,
            type=item_type,
            rooms=BATHROOMS,
            assets=("sink",),
            # A toothbrush is personal; the soap and sponge at the basin are not.
            owner_role=0 if item_type == "toothbrush" else None,
        )
        for item_type in WASH_ITEMS
    )
    episodes = (MorningRoutineEpisode,)
