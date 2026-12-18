"""Eating breakfast: the shared meal episode on a morning clock."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from .meal import BREAKFAST_WINDOW, MealEpisode, MealScenario


class BreakfastEpisode(MealEpisode):
    name = "breakfast"
    WINDOW: ClassVar[tuple[time, time]] = BREAKFAST_WINDOW


class BreakfastScenario(MealScenario):
    name = "breakfast"
    description = (
        "Somebody comes to the table where breakfast has been laid out, takes "
        "a seat if one is within reach of it, eats their portion and gets up "
        "again, leaving the empty plate behind."
    )
    episodes = (BreakfastEpisode,)
