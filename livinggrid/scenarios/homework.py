"""Evening homework routine: take out the notebook, study, tidy up."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.living.episode import Priority
from livinggrid.living.scenario import Actor, Prop, Scenario
from .staged_activity import StagedActivityEpisode

HOMEWORK_ITEMS = ("notebook", "pen")
HOMEWORK_ROOMS = ("kids_bedroom", "bedroom")


class HomeworkEpisode(StagedActivityEpisode):
    name = "homework"
    WINDOW: ClassVar[tuple[time, time]] = (time(16, 30), time(19, 30))
    ACTIVITY = "studying"
    ITEM_KEYS = HOMEWORK_ITEMS
    ACTIVITY_ITEM = "notebook"
    SEAT_TYPE = "chair"
    timeout = 3_000
    # An obligation rather than a pastime: it outranks the rest of the kit.
    priority = Priority.CHORE


class HomeworkScenario(Scenario):
    name = "homework"
    description = "A student sits at a desk with a notebook and pen, studies, and tidies up."
    actors = (Actor(("student",)),)
    repeats = -1
    gaps = (12 * 3_600,)
    props = (
        Prop(
            key="work-part",
            kind="asset",
            type="desk",
            rooms=HOMEWORK_ROOMS,
            policy="require",
            part_item_type="notebook",
        ),
        *tuple(
            Prop(
                key=item_type,
                type=item_type,
                rooms=HOMEWORK_ROOMS,
                assets=("book_shelf", "desk"),
                owner_role=0,
            )
            for item_type in HOMEWORK_ITEMS
        ),
    )
    episodes = (HomeworkEpisode,)
