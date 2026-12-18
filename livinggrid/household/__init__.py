"""The household domain: the house model, the catalog of types, and the transitions that change the house."""

from .catalog import SceneConfig, load_scene
from .env import HouseholdEnv
from .model.agents import Action, ActionResult
from .model.house import HouseWorld
from .transitions import household_transitions
