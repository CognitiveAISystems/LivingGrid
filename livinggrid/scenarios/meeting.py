"""Office meeting: four colleagues sit round the table, talk, and disperse.

The discussion is an occupation of the conference table itself — that is what
carries `activity:discussing` — so a seat by the table is all a participant
needs. Chairs are found by proximity rather than declared as props: a bound
chair could be staged in a different room from the table it must stand beside.
"""

from __future__ import annotations

from datetime import time
from typing import ClassVar

from livinggrid.household.model.agents import PRESENT

from livinggrid.living.episode import Priority
from livinggrid.living.scenario import Actor, Prop, Scenario
from .gathering import GatheringEpisode

# Room types are matched verbatim against what the house configs declare.
MEETING_ROOMS = ("meeting-room", "board_meeting-room", "conference-room")
ROLE_COUNT = 4


class MeetingEpisode(GatheringEpisode):
    name = "meeting"
    WINDOW: ClassVar[tuple[time, time]] = (time(10), time(16))
    ACTIVITY = "discussing"
    ANCHOR_KEY = "table"
    # Half an hour of discussion, plus the walk from an open-space desk through
    # two corridors and back off the chair at the end.
    timeout = 3_600
    # Diaried work, not a pastime: it outranks what else could fill the hour.
    priority = Priority.BODY


class MeetingScenario(Scenario):
    """Colleagues gather in a meeting room, discuss, and go back to work."""

    name = "meeting"
    description = "Four colleagues gather round a conference table, discuss, and disperse."
    scenes = ("office",)
    actors = tuple(Actor((PRESENT,)) for _ in range(ROLE_COUNT))
    repeats = -1
    gaps = (7_200,)
    props = (
        Prop(
            key="table",
            kind="asset",
            type="conference_table",
            rooms=MEETING_ROOMS,
            policy="require",
        ),
    )
    episodes = (MeetingEpisode,)
