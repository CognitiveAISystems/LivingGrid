"""Evening reading routine: fetch a book, read, and return it."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.living.scenario import Actor, Prop, Scenario
from .staged_activity import StagedActivityEpisode

READING_ROOMS = ("living-room", "main_living-room")


class ReadingEpisode(StagedActivityEpisode):
    name = "reading"
    WINDOW: ClassVar[tuple[time, time]] = (time(19, 30), time(22, 30))
    ACTIVITY = "reading"
    ITEM_KEYS = ("book",)
    ACTIVITY_ITEM = "book"


class ReadingScenario(Scenario):
    name = "reading"
    description = "A reader takes a book from a shelf, reads on their sofa, and returns it."
    actors = (Actor(("reader",)),)
    repeats = -1
    gaps = (3_600,)
    props = (
        Prop(
            key="work-part",
            kind="asset",
            type="sofa",
            rooms=READING_ROOMS,
            owner_role=0,
            policy="require",
            part_item_type="book",
        ),
        Prop(
            key="book",
            type="book",
            rooms=READING_ROOMS,
            assets=("shelf", "book_shelf"),
            owner_role=0,
        ),
    )
    episodes = (ReadingEpisode,)
