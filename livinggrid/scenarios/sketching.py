"""Afternoon sketching routine: stage drawing tools, draw, and tidy up."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.living.scenario import Actor, Prop, Scenario
from .staged_activity import StagedActivityEpisode

SKETCHING_ITEMS = ("sketchbook", "pencil")
SKETCHING_ROOMS = ("kids_bedroom",)


class SketchingEpisode(StagedActivityEpisode):
    name = "sketching"
    WINDOW: ClassVar[tuple[time, time]] = (time(15), time(21, 30))
    ACTIVITY = "sketching"
    ITEM_KEYS = SKETCHING_ITEMS
    ACTIVITY_ITEM = "sketchbook"
    SEAT_TYPE = "chair"


class SketchingScenario(Scenario):
    name = "sketching"
    description = "A sketcher takes an album and pencil to a desk, draws, and puts them away."
    actors = (Actor(("sketcher",)),)
    repeats = -1
    gaps = (3_600,)
    props = (
        Prop(
            key="work-part",
            kind="asset",
            type="desk",
            rooms=SKETCHING_ROOMS,
            policy="require",
            part_item_type="sketchbook",
        ),
        *tuple(
            Prop(
                key=item_type,
                type=item_type,
                rooms=SKETCHING_ROOMS,
                assets=("book_shelf",),
                owner_role=0,
            )
            for item_type in SKETCHING_ITEMS
        ),
    )
    episodes = (SketchingEpisode,)
