"""Evening knitting routine: fetch the kit, knit, and put it away."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.living.scenario import Actor, Prop, Scenario
from .staged_activity import StagedActivityEpisode

KNITTING_ITEMS = ("yarn", "knitting-needles")
KNITTING_ROOMS = ("living-room", "main_living-room")


class KnittingEpisode(StagedActivityEpisode):
    name = "knitting"
    WINDOW: ClassVar[tuple[time, time]] = (time(19, 30), time(22, 30))
    ACTIVITY = "knitting"
    ITEM_KEYS = KNITTING_ITEMS
    ACTIVITY_ITEM = "knitting-needles"


class KnittingScenario(Scenario):
    name = "knitting"
    description = "A knitter takes yarn and needles to their sofa, knits, and puts them away."
    actors = (Actor(("knitter",)),)
    repeats = -1
    gaps = (3_600,)
    props = (
        Prop(
            key="work-part",
            kind="asset",
            type="sofa",
            rooms=KNITTING_ROOMS,
            owner_role=0,
            policy="require",
            part_item_type="knitting-needles",
        ),
        *tuple(
            Prop(
                key=item_type,
                type=item_type,
                rooms=KNITTING_ROOMS,
                assets=("shelf", "book_shelf"),
                owner_role=0,
            )
            for item_type in KNITTING_ITEMS
        ),
    )
    episodes = (KnittingEpisode,)
