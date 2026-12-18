"""Eating lunch: the shared meal episode on a midday clock."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from .meal import LUNCH_WINDOW, MealEpisode, MealScenario


class LunchEpisode(MealEpisode):
    name = "lunch"
    WINDOW: ClassVar[tuple[time, time]] = LUNCH_WINDOW


class LunchScenario(MealScenario):
    name = "lunch"
    description = (
        "Somebody comes to the table where the roast has been served, takes a "
        "seat if one is within reach of it, eats their helping and gets up "
        "again, leaving the dirty plate behind."
    )
    episodes = (LunchEpisode,)
