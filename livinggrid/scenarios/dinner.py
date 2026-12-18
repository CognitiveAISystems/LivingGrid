"""Eating dinner: the shared meal episode on an evening clock."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from .meal import DINNER_WINDOW, MealEpisode, MealScenario


class DinnerEpisode(MealEpisode):
    name = "dinner"
    WINDOW: ClassVar[tuple[time, time]] = DINNER_WINDOW


class DinnerScenario(MealScenario):
    name = "dinner"
    description = (
        "Somebody comes to the table where the rice and the fried meat have "
        "been served, takes a seat if one is within reach of it, eats their "
        "helping and gets up again, leaving the dirty plate behind."
    )
    episodes = (DinnerEpisode,)
