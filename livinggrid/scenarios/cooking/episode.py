"""Shared base for the cooking routines.

The three recipes differ in what they cook, not in how a cook moves around a
kitchen: they all bind tools to the part those tools started on, put a tool
back where it came from, and read the worktop off the board rather than off a
bound prop. That is what lives here.
"""

from __future__ import annotations

from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.agents import Action
from livinggrid.household.model.graph import ITEM, PART, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.heat import COOKS, FRY

from livinggrid.living.episode import Episode, Priority, window_reservation
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import ScenarioContext
from livinggrid.living.queries import at_home, open_step, part_of_type


class CookingEpisode(Episode):
    """One phase of a recipe, played out in a kitchen."""

    # A meal has to be cooked before it can be eaten, so the recipe carries the
    # sitting's rank and its window is held the same way.
    priority = Priority.BODY
    # Props the cook picks up and must put down again. Declared per recipe;
    # `_stow_step` frees a hand by returning any of these that is not in use.
    tool_keys: ClassVar[tuple[str, ...]] = ()
    # The prop key naming the appliance the recipe cooks on: `hob` for the ones
    # that fry and boil, `oven` for the one that bakes.
    heat_key: ClassVar[str] = "hob"

    def __init__(self, ctx: ScenarioContext) -> None:
        super().__init__(ctx)
        # Where each tool stood when the episode started, so tidying can put it
        # back there rather than anywhere that happens to accept it.
        self._homes: dict[str, int | None] = {}

    @property
    def required_stations(self) -> set[int]:
        """The heat source, held for the whole recipe."""
        return set(self.ctx.props.get(self.heat_key) or ())

    def reservation_window(self, state: HouseWorld) -> tuple[int, int] | None:
        """Keep the hour the meal has to be cooked in free of lesser work."""
        return None if self.WINDOW is None else window_reservation(state, self.WINDOW)

    def _stock(self, state: HouseWorld, key: str) -> list[int]:
        """What the larder holds, asked of the world for readiness only.

        The staged stock was eaten days ago and what is in the cupboard now
        came home in a shopping bag under ids this episode never saw. The
        action phase reads the ids latched at `on_start` instead, because the
        larder's answer changes as things are lifted out of it.
        """
        return at_home(state, self.prop_candidates(state, key))

    def _restock(self, state: HouseWorld, keys: tuple[str, ...]) -> None:
        """Latch this pass's ingredients onto the prop keys that name them."""
        for key in keys:
            fresh = self._stock(state, key)
            if fresh:
                self.ctx.props[key] = fresh

    def _packed(self, state: HouseWorld, container_id: int) -> list[int]:
        """What is sealed inside this pack or tray.

        Contents are read off the container rather than queried by type: a
        kitchen holds meat the cook did not buy, and a tray's own chicken is
        the only chicken this recipe is entitled to.
        """
        return sorted(
            child_id
            for part_id in state.children.get(container_id, ())
            for child_id in state.children.get(part_id, ())
        )

    def _item(self, state: HouseWorld, entity_id: int) -> Entity | None:
        entity = state.entities.get(entity_id)
        return entity if kind(entity) == ITEM else None

    def _board_part(self, state: HouseWorld) -> int | None:
        return part_of_type(state, self._prop("board"), "board")

    def _fry_part(self, state: HouseWorld) -> int | None:
        return state.object(self._prop("pan")).part_with(COOKS, FRY)

    def _station(self, state: HouseWorld) -> int | None:
        """The worktop the board stands on, which is where the knife work is.

        A kitchen may have two countertops and staging is free to use either,
        so the board says where the work happens rather than a bound prop
        guessing at it.
        """
        board = self._item(state, self._prop("board"))
        part = state.entities.get(state.parent(board.id)) if board else None
        return state.parent(part.id) if kind(part) == PART else None

    def _put_back(self, state: HouseWorld, key: str) -> Action | Intent | None:
        home = self._homes.get(key)
        if home is None:
            return None
        step = open_step(state, home)
        return step if step is not None else Intent("place", target=home)

    def _stow_step(self, state: HouseWorld, hands: list[int], keep: str | None = None) -> Action | Intent | None:
        """Put down any tool that is not the one about to be used.

        Two hands is two hands: a cook still holding the ladle and the knife
        has nowhere to put the next thing, and the pickup silently never
        completes.
        """
        for key in self.tool_keys:
            if key != keep and self._prop(key) in hands:
                return self._put_back(state, key)
        return None

