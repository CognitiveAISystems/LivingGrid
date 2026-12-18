"""The household's own scenarios: ambient human routines, by name."""

from __future__ import annotations

from livinggrid.living.scenario import Scenario
from .board_game import BoardGameScenario
from .breakfast import BreakfastScenario
from .clear_table import ClearTableScenario
from .cooking import CookBreakfastScenario, CookDinnerScenario, CookLunchScenario
from .dinner import DinnerScenario
from .evening_shower import EveningShowerScenario
from .grocery_run import GroceryRunScenario
from .homework import HomeworkScenario
from .knitting import KnittingScenario
from .lunch import LunchScenario
from .meeting import MeetingScenario
from .morning_routine import MorningRoutineScenario
from .office_lunch import OfficeLunchScenario
from .office_workday import OfficeWorkdayScenario
from .printing import PrintingScenario
from .put_away_dishes import PutAwayDishesScenario
from .reading import ReadingScenario
from .school_day import SchoolDayScenario
from .serve import ServePortionScenario
from .sketching import SketchingScenario
from .soldering import SolderingScenario
from .take_out_trash import TakeOutTrashScenario
from .tea_break import TeaBreakScenario
from .wash_up import WashUpScenario
from .watch_movie import WatchMovieScenario

SCENARIO_REGISTRY: dict[str, type[Scenario]] = {
    "board_game": BoardGameScenario,
    "breakfast": BreakfastScenario,
    "clear_table": ClearTableScenario,
    "cook_breakfast": CookBreakfastScenario,
    "cook_dinner": CookDinnerScenario,
    "cook_lunch": CookLunchScenario,
    "dinner": DinnerScenario,
    "evening_shower": EveningShowerScenario,
    "grocery_run": GroceryRunScenario,
    "homework": HomeworkScenario,
    "knitting": KnittingScenario,
    "lunch": LunchScenario,
    "meeting": MeetingScenario,
    "morning_routine": MorningRoutineScenario,
    "office_lunch": OfficeLunchScenario,
    "office_workday": OfficeWorkdayScenario,
    "printing": PrintingScenario,
    "put_away_dishes": PutAwayDishesScenario,
    "reading": ReadingScenario,
    "school_day": SchoolDayScenario,
    "serve_portion": ServePortionScenario,
    "sketching": SketchingScenario,
    "soldering": SolderingScenario,
    "take_out_trash": TakeOutTrashScenario,
    "tea_break": TeaBreakScenario,
    "wash_up": WashUpScenario,
    "watch_movie": WatchMovieScenario,
}


def scenario_classes(domain: str) -> tuple[type[Scenario], ...]:
    """Registered routines of a domain; a house runs those it has people to cast."""
    return tuple(scenario for scenario in SCENARIO_REGISTRY.values() if domain in scenario.scenes)
