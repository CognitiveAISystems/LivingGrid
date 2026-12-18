"""What a benchmark takes from LivingGrid: the environment, the means to write scenarios and transitions, and the world to read.

A benchmark imports from here, and pictures from `livinggrid.renderer`; everything else is the simulator's own.
"""

# The environment and the run it drives.
from livinggrid.core.world import Applied, Entity
from livinggrid.generation import SceneGenerationError
from livinggrid.household.catalog import SceneConfig, load_scene
from livinggrid.household.transitions.clock import SECONDS_PER_TICK
from livinggrid.household.model.places import EPOCH, START
from livinggrid.living.director import Director
from livinggrid.living.env import LivingGrid, StepResult
from livinggrid.living.scheduler import OpportunisticScheduler, StartRequest

# Writing scenarios: what they declare, the phases they run, and what their people do.
from livinggrid.household.model.agents import Action, ActionResult
from livinggrid.living.episode import BACKGROUND, Episode, EpisodeAction, Priority, window_reservation
from livinggrid.living.intents import Intent, stow_part
from livinggrid.living.intents.navigation import nearest_to_face, path_length_facing_to_facing, path_length_to_face, reachable_stances
from livinggrid.living.persona import owned
from livinggrid.living.queries import holding, nearest, open_step, step_aside
from livinggrid.living.scenario import Actor, Prop, Scenario, ScenarioContext, ScenarioRun, is_placed, items_of_type

# Reading the world: kinds, the keys of the predicates benchmarks name, and the state with its views.
from livinggrid.household.model.graph import AGENT, ASSET, ITEM, PART, ROOM, kind
from livinggrid.household.model.agents import IN_ROOM, NEXT_ROOMS, WHOLE_HOUSE
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.model.objects import LID, LOCKED, OWNED, PRESENT
from livinggrid.household.transitions.cleaning import COATED, DIRTY, SHARP_DEBRIS, Rub
from livinggrid.household.transitions.liquids import SOURCE, TEMPERATURE
from livinggrid.household.transitions.switches import POWERED
from livinggrid.household.transitions.food import BURNED, SPRINKLED
from livinggrid.household.transitions.heat import BREWABLE, HEATS
from livinggrid.household.transitions.activity import running_vacuum
from livinggrid.household.transitions.appliances import DETERGENT_DOSE, WASH_SECONDS
from livinggrid.household.transitions import heard_by

# Extending the world: transitions of a package's own, run among the household ones, and the sounds they make.
from livinggrid.core.world import Transition
from livinggrid.household.model.agents import FALLEN, OCCUPIES, POSTURE
from livinggrid.household.model.keys import Property, State
from livinggrid.household.transitions import LOUDNESS, household_transitions
from livinggrid.household.transitions.transition import ActionTransition
from livinggrid.household.transitions.voice import Voice
