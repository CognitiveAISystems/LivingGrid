"""Execute episode lifecycles and expose facts to schedulers and observers."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from random import Random

from livinggrid.core.world import Applied
from livinggrid.household.catalog import PersonaInner
from livinggrid.household.model.agents import PRESENT, Action
from livinggrid.household.model.graph import AGENT
from livinggrid.household.model.house import HouseWorld

from .episode import BACKGROUND, Episode
from .intents import Intent, stow_part
from .persona import AgendaController
from .scenario import Scenario, ScenarioRun
from .scheduler import OpportunisticScheduler, Scheduler, StartRequest

EpisodeCallback = Callable[[StartRequest, Episode, HouseWorld], None]
# A scenario the scheduler considered and refused this tick, and why.
BlockCallback = Callable[[str, str], None]


class Director:
    """Execute episode lifecycles under a replaceable scheduling policy."""

    def __init__(
        self,
        runs: list[ScenarioRun],
        personas: dict[int, PersonaInner],
        scheduler: Scheduler | None = None,
    ) -> None:
        self.runs = runs
        self.scheduler = scheduler if scheduler is not None else OpportunisticScheduler()
        self.active: list[StartRequest] = []
        self.starts_by_agent: dict[int, int] = {}
        self.on_start: list[EpisodeCallback] = []
        self.on_update: list[EpisodeCallback] = []
        self.on_finish: list[EpisodeCallback] = []
        self.on_block: list[BlockCallback] = []
        self._background = AgendaController(personas)

    def __getstate__(self) -> dict:
        return vars(self) | {"on_start": [], "on_update": [], "on_finish": [], "on_block": []}

    def update(self, state: HouseWorld, rng: Random, events: Iterable[Applied] = ()) -> None:
        """Pass the tick's events to the active episodes and to the phases whose next one has not started; end the finished ones and start what the scheduler admits."""
        events = list(events)
        for request in self.active:
            run = self.runs[request.run_index]
            run.episodes[request.episode_index].trace.extend(events)
        active = {request.run_index for request in self.active}
        for index, run in enumerate(self.runs):
            if index not in active and 0 < run.episode_index < len(run.episodes):
                run.episodes[run.episode_index - 1].trace.extend(events)
        self._advance_active(state, state.tick)
        self.scheduler.update(self, state, rng)

    def start(self, request: StartRequest, state: HouseWorld, rng: Random) -> Episode | None:
        """Apply a requested activation; admission policy belongs to the scheduler."""
        run = self.runs[request.run_index]
        if request.new_pass:
            run.new_pass()
        run.episode_index = request.episode_index
        run.ctx.actors = list(request.actors)
        episode = run.episodes[request.episode_index]
        if not episode.ready(state):
            return None
        episode.started_at = state.tick
        episode.done_tick = None
        episode.trace = []
        # Activated only once it has actually started: an ``on_start`` that raises
        # leaves a half-built episode, and an entry here would keep ``update``
        # calling into it every tick.
        episode.on_start(state, Random(request.seed) if request.seed is not None else rng)
        self.active.append(request)
        for agent_id in request.actors:
            self.starts_by_agent[agent_id] = self.starts_by_agent.get(agent_id, 0) + 1
        for callback in self.on_start:
            callback(request, episode, state)
        return episode

    def _advance_active(self, state: HouseWorld, tick: int) -> None:
        still_active: list[StartRequest] = []
        for request in self.active:
            run = self.runs[request.run_index]
            episode = run.episodes[request.episode_index]
            episode.update(state)
            for callback in self.on_update:
                callback(request, episode, state)
            elapsed = tick - episode.started_at
            # A replayed activation holds its recorded span; otherwise the episode decides.
            over = (
                elapsed >= request.duration
                if request.duration is not None
                else episode.finished(elapsed)
            )
            if not over:
                still_active.append(request)
                continue
            for callback in self.on_finish:
                callback(request, episode, state)
            for agent_id in episode.required_agents:
                run.last_finished[agent_id] = tick
            run.episode_index += 1
            if run.episode_index >= len(run.episodes):
                if not run.scenario.loops:
                    run.runs_left -= 1
                if run.scenario.loops or run.runs_left > 0:
                    run.new_pass()
        self.active = still_active

    @property
    def last_finished_for_agent(self) -> dict[int, int]:
        """When each agent last finished an episode of any scenario."""
        last: dict[int, int] = {}
        for run in self.runs:
            for agent_id, tick in run.last_finished.items():
                last[agent_id] = max(tick, last.get(agent_id, tick))
        return last

    def is_done(self) -> bool:
        """Whether the current scheduler has exhausted its work."""
        return self.scheduler.is_done(self)

    def busy_agents(self) -> set[int]:
        busy: set[int] = set()
        for request in self.active:
            run = self.runs[request.run_index]
            busy |= run.episodes[request.episode_index].required_agents
        return busy

    def busy_stations(self) -> set[int]:
        """Asset an active episode has already settled somebody at."""
        claimed: set[int] = set()
        for request in self.active:
            run = self.runs[request.run_index]
            claimed |= run.episodes[request.episode_index].required_stations
        return claimed

    def npc_actions(self, state: HouseWorld, controlled: set[int]) -> dict[int, Action | Intent | None]:
        """Return actions for the agents nobody controls from outside."""
        actions: dict[int, Action | Intent | None] = {}
        for agent in state.of(AGENT):
            aid = agent.id
            if aid in controlled:
                continue
            episode = self.active_episode_for(aid)
            if episode is not None:
                action = episode.action(state, aid)
                # A goal already met still holds its slot; the cast lives normally.
                if action is None and episode.done_tick is not None:
                    action = BACKGROUND
                if action is BACKGROUND:
                    action = self._background.intent_for(state, aid)
                if action is None:
                    action = self._idle_stow_intent(state, aid)
            elif PRESENT.has(agent):
                # Nobody carries yesterday's business: a free hand comes first.
                action = self._idle_stow_intent(state, aid) or self._background.intent_for(state, aid)
            else:
                action = self._background.intent_for(state, aid)
            actions[aid] = action
        return actions

    def _idle_stow_intent(self, state: HouseWorld, agent_id: int) -> Intent | None:
        part = stow_part(state, agent_id)
        return Intent("place", part) if part else None

    def active_episode_for(self, agent_id: int) -> Episode | None:
        for request in self.active:
            run = self.runs[request.run_index]
            episode = run.episodes[request.episode_index]
            if agent_id in episode.required_agents:
                return episode
        return None

    def active_pairs(self) -> list[tuple[Scenario, Episode]]:
        return [
            (
                self.runs[request.run_index].scenario,
                self.runs[request.run_index].episodes[request.episode_index],
            )
            for request in self.active
        ]

    def refuse(self, scenario: str, reason: str) -> None:
        """Tell the observers the scheduler refused a scenario this tick: its cast was busy, the world not ready, its station taken, its cooldown running, or its window reserved."""
        for hook in self.on_block:
            hook(scenario, reason)
