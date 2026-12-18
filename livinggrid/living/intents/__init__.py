"""Intents: goals an agent pursues over many ticks, the routes walked toward them, and the verbs that resolve them."""

from .intent import VERBS, Intent, Verb, approach, go_to, stow_part
from .navigation import IntentStep, Navigator
