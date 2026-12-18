"""Shared workflow for washing: soap a scrub tool, rub yourself, put the kit back.

Washing leaves no durable state on a body — `Rub` only emits `face_washed` — so the
routines wait on events and on the kit returning to where it started. Subclasses
supply `action` and `done`, and inherit everything about the kit.
"""

from __future__ import annotations

from random import Random
from typing import ClassVar

from livinggrid.core.world import Entity
from livinggrid.household.model.graph import ITEM, kind
from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.cleaning import COATED

from livinggrid.living.episode import Episode
from livinggrid.living.intents import Intent
from livinggrid.living.scenario import is_placed

# Every room type a house washes in, across both houses.
BATHROOMS = ("bathroom", "master_bathroom", "wc", "shower_wc")


class HygieneEpisode(Episode):
    """Carry a small wash kit through a routine and return it to its shelf."""

    ITEM_KEYS: ClassVar[tuple[str, ...]] = ()
    SOAP_KEY: ClassVar[str] = ""
    SCRUB_KEY: ClassVar[str] = ""

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._items: dict[str, int] = {}
        self._home: dict[str, int] = {}

    def on_start(self, state: HouseWorld, rng: Random) -> None:
        del rng
        if self.SOAP_KEY not in self.ITEM_KEYS or self.SCRUB_KEY not in self.ITEM_KEYS:
            raise RuntimeError(f"{self.name} has an invalid wash kit definition")
        self._items = {key: self._prop(key) for key in self.ITEM_KEYS}
        self._home = {key: self._home_part(key) for key in self.ITEM_KEYS}

    def _item(self, state: HouseWorld, key: str) -> Entity:
        item = state.entities.get(self._items[key])
        if kind(item) != ITEM:
            raise RuntimeError(f"{self.name} item {key!r} disappeared")
        return item

    def _washed(self, state: HouseWorld) -> bool:
        return self.did("rubbing", self._agent_id)

    def _soaped(self, state: HouseWorld) -> bool:
        return COATED.of(self._item(state, self.SCRUB_KEY)) == "soap"

    def _held_key(self, state: HouseWorld) -> str | None:
        """Which kit item is in hand, if any."""
        hands = state.agent(self._agent_id).held
        for key, item_id in self._items.items():
            if item_id in hands:
                return key
        return None

    def _kit_home(self, state: HouseWorld) -> bool:
        return all(state.parent(self._item(state, key).id) == self._home[key] for key in self.ITEM_KEYS)

    def _kit_available(self, state: HouseWorld) -> bool:
        """Whether every piece can still be reached for.

        A thing in somebody else's hand has no position, so reaching for it is
        an intent that can never apply: the routine waits out its whole budget
        on a sponge nobody can see. The kit is either here or this is not the
        moment for washing.
        """
        hands = state.agent(self._agent_id).held
        return all(
            self._items[key] in hands or is_placed(state, self._items[key])
            for key in self.ITEM_KEYS
        )

    def _soap_step(self, state: HouseWorld) -> Intent | None:
        """Squeeze the soap onto the scrub tool where it rests; None once soaped.

        The soap goes back on its shelf as part of the step, so the hand is
        free by the time the step reports itself finished.
        """
        if not self._kit_available(state):
            return None
        held = self._held_key(state)
        if self._soaped(state):
            if held == self.SOAP_KEY:
                return Intent("place", target=self._home[held])
            return None
        if held is None:
            return Intent("pickup", target=self._items[self.SOAP_KEY])
        if held != self.SOAP_KEY:
            return Intent("place", target=self._home[held])
        return Intent("pour", target=self._items[self.SCRUB_KEY])

    def _rub_step(self, state: HouseWorld) -> Intent:
        """Take the soaped tool in hand and wash oneself with it."""
        held = self._held_key(state)
        if held == self.SCRUB_KEY:
            return Intent("rub", target=self._agent_id)
        if held is not None:
            return Intent("place", target=self._home[held])
        return Intent("pickup", target=self._items[self.SCRUB_KEY])

    def _use_step(self, state: HouseWorld, key: str) -> Intent:
        """Take a kit item in hand and run its activity."""
        held = self._held_key(state)
        if held == key:
            return Intent("use", target=self._items[key])
        if held is not None:
            return Intent("place", target=self._home[held])
        return Intent("pickup", target=self._items[key])

    def _restore_step(self, state: HouseWorld) -> Intent | None:
        """Put the kit back where it was found; None once every piece is home.

        A piece somebody else took is theirs to put away, not this routine's to
        stand and wait for.
        """
        held = self._held_key(state)
        if held is not None:
            return Intent("place", target=self._home[held])
        if not self._kit_available(state):
            return None
        for key in self.ITEM_KEYS:
            if state.parent(self._item(state, key).id) != self._home[key]:
                return Intent("pickup", target=self._items[key])
        return None

