"""Scheduling contract and opportunistic admission policy."""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import TYPE_CHECKING, Protocol

from livinggrid.household.model.house import HouseWorld
from livinggrid.household.transitions.clock import SECONDS_PER_TICK

from .scenario import Actor

if TYPE_CHECKING:
    from .director import Director
    from .scenario import ScenarioRun


MIN_EPISODE_GAP_SECONDS = 60 * 5
MIN_EPISODE_GAP_TICKS = MIN_EPISODE_GAP_SECONDS // SECONDS_PER_TICK


@dataclass(frozen=True)
class StartRequest:
    """One requested activation; future activation deadlines belong here."""

    run_index: int
    episode_index: int
    actors: tuple[int, ...]
    new_pass: bool
    seed: int | None
    # Ticks this activation holds its cast; None lets the episode decide.
    duration: int | None = None


class Scheduler(Protocol):
    def update(self, director: Director, state: HouseWorld, rng: Random) -> None: ...

    def is_done(self, director: Director) -> bool: ...


class OpportunisticScheduler:
    """Admit ready episodes subject to cast availability, gaps and reservations."""

    def __init__(self, seeds: Random | None = None) -> None:
        self._seeds = seeds

    def update(self, director: Director, state: HouseWorld, rng: Random) -> None:
        candidates = self._collect_candidates(director, state, director.busy_agents())
        if not candidates:
            return
        rng.shuffle(candidates)
        runs = director.runs
        candidates.sort(
            key=lambda c: -runs[c[0]].episodes[runs[c[0]].episode_index].priority
        )
        idx, actors = candidates[0]
        request = StartRequest(
            run_index=idx,
            episode_index=runs[idx].episode_index,
            actors=tuple(actors),
            new_pass=False,
            seed=self._seeds.randrange(2**31) if self._seeds is not None else None,
        )
        director.start(request, state, rng)

    def _collect_candidates(
        self, director: Director, state: HouseWorld, busy: set[int]
    ) -> list[tuple[int, list[int]]]:
        candidates: list[tuple[int, list[int]]] = []
        tick = state.tick
        claimed_stations = director.busy_stations()
        unavailable = busy | {
            agent_id
            for agent_id, last in director.last_finished_for_agent.items()
            if tick - last < MIN_EPISODE_GAP_TICKS
        }
        # Personal runs of one routine share props and must queue by scenario name.
        active_names = {
            director.runs[request.run_index].scenario.name for request in director.active
        }
        reservations: dict[int, tuple[int, int] | None] = {}
        for idx, run in enumerate(director.runs):
            if run.scenario.name in active_names or run.episode_index >= len(run.episodes):
                continue
            name = run.scenario.name
            episode = run.episodes[run.episode_index]
            # Provisional casting must update the context before ready() reads it.
            chosen = self._choose_actors(director, state, run, unavailable)
            if chosen is None:
                director.refuse(name, "no_actor")
                continue
            if not episode.ready(state):
                director.refuse(name, "not_ready")
                continue
            if episode.required_agents & unavailable:
                director.refuse(name, "no_actor")
                continue
            if episode.required_stations & claimed_stations:
                director.refuse(name, "station")
                continue
            if not self._scenario_gap_ok(run, episode.required_agents, tick):
                director.refuse(name, "gap")
                continue
            if self._overlaps_reservation(director, state, idx, reservations):
                director.refuse(name, "reserved")
                continue
            candidates.append((idx, chosen))
        return candidates

    def _overlaps_reservation(
        self, director: Director, state: HouseWorld, candidate_idx: int, reservations: dict[int, tuple[int, int] | None]
    ) -> bool:
        """Whether this candidate would run into a window something above it holds; `reservations` keeps this tick's windows by run."""
        run = director.runs[candidate_idx]
        candidate = run.episodes[run.episode_index]
        tick = state.tick
        candidate_clear_tick = tick + candidate.timeout + MIN_EPISODE_GAP_TICKS
        for idx, run in enumerate(director.runs):
            if idx == candidate_idx or run.episode_index >= len(run.episodes):
                continue
            pending = run.episodes[run.episode_index]
            if pending.priority <= candidate.priority:
                continue
            if not (
                candidate.required_agents & pending.required_agents
                or candidate.required_stations & pending.required_stations
            ):
                continue
            if idx not in reservations:
                reservations[idx] = pending.reservation_window(state)
            reservation = reservations[idx]
            if reservation is not None:
                start, end = reservation
                if tick < end and start < candidate_clear_tick:
                    return True
        return False

    def _choose_actors(
        self, director: Director, state: HouseWorld, run: ScenarioRun, unavailable: set[int]
    ) -> list[int] | None:
        """Recast unowned slots per pass; keep the entire cast within a pass."""
        chosen: list[int] = []
        required = run.episodes[run.episode_index].required_agents
        for slot, actor in enumerate(run.scenario.actors):
            if run.ctx.actors[slot] not in required:
                chosen.append(run.ctx.actors[slot])
                continue
            if run.episode_index == 0 and slot not in run.scenario.owned_slots:
                pool = [
                    agent_id
                    for agent_id in run.candidates[slot]
                    if agent_id not in chosen
                    and self._available(state, agent_id, actor, unavailable)
                ]
                pool.sort(key=lambda aid: (director.starts_by_agent.get(aid, 0), aid))
            else:
                agent_id = run.ctx.actors[slot]
                pool = (
                    [agent_id]
                    if self._available(state, agent_id, actor, unavailable)
                    else []
                )
            if not pool:
                return None
            chosen.append(pool[0])
        run.ctx.actors = chosen
        return chosen

    @staticmethod
    def _available(
        state: HouseWorld, agent_id: int, actor: Actor, unavailable: set[int]
    ) -> bool:
        return agent_id not in unavailable and actor.fits(state, agent_id)

    @staticmethod
    def _scenario_gap_ok(run: ScenarioRun, required: set[int], tick: int) -> bool:
        """Whether every member of the prospective cast is off this scenario's cooldown."""
        gaps = run.scenario.gaps
        gap_idx = run.episode_index - 1
        # A pass that has come round again waits out the last gap, whether the
        # scenario loops forever or has a `repeats` budget left: without this a
        # finite-repeats routine reads `gaps[-1]` as index -1, falls through to
        # zero and rearms the instant it finishes.
        if run.episode_index == 0:
            gap_idx = len(gaps) - 1
        gap = gaps[gap_idx] if 0 <= gap_idx < len(gaps) else 0
        if run.scenario.shared_gap:
            last = max(run.last_finished.values(), default=None)
            return last is None or tick - last >= gap
        return all(
            agent_id not in run.last_finished or tick - run.last_finished[agent_id] >= gap
            for agent_id in required
        )

    def is_done(self, director: Director) -> bool:
        return all(
            run.scenario.loops
            or (run.episode_index >= len(run.episodes) and run.runs_left <= 0)
            for run in director.runs
        )
