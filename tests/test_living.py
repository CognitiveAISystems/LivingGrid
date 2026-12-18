"""The living layer: scenarios, staged props, episodes and the people's own schedule."""

from datetime import time

from support import Action, Episode, Intent, Priority, Scenario, held_by, make_env, rests_on

from livinggrid.household.model.agents import PRESENT
from livinggrid.living.scenario import Actor, Prop


class TidyBookEpisode(Episode):
    """The resident carries the staged book to the sofa."""

    name = "tidy_book"
    WINDOW = (time(6), time(23))
    timeout = 3000
    priority = Priority.CRITICAL

    def action(self, state, agent_id):
        book, sofa = self._prop("book"), self._prop("sofa")
        if book in held_by(state, agent_id):
            return Intent("place", sofa)
        return None if self.done(state) else Intent("pickup", book)

    def done(self, state):
        return rests_on(state, self._prop("book")) == self._prop("sofa")


class TidyBook(Scenario):
    name = "tidy_book"
    scenes = ("home",)
    actors = (Actor((PRESENT,)),)
    props = (
        Prop(key="sofa", kind="asset", type="sofa", policy="require"),
        Prop(key="book", type="book", assets=("table",)),
    )
    episodes = (TidyBookEpisode,)


def test_a_scenario_stages_its_props_and_its_episode_reaches_the_goal():
    sim = make_env("simple", 0, scenarios=(TidyBook,))
    sofa = sim.assets("sofa")[0]
    john = sim.agents()[1]
    for _ in range(3000):
        sim.wait(1)
        if ("tidy_book", True) in sim.episodes:
            break
    assert ("tidy_book", True) in sim.episodes
    books = [book for book in sim.items("book") if sim.holder(book) == sofa]
    assert books
    assert sim.seen("placing", agent=john, target=books[0])


def test_a_scenario_for_another_domain_is_not_staged():
    class OfficeOnly(TidyBook):
        name = "office_only"
        scenes = ("office",)

    sim = make_env("simple", 0, scenarios=(OfficeOnly,))
    sim.wait(600)
    assert not [name for name, _ in sim.episodes if name == "office_only"]


def test_a_resident_stays_by_the_bed_through_the_night_block():
    sim = make_env("simple", 0)
    john = sim.agents()[1]
    bed = sim.assets("bed")[0]
    sim.wait(240)
    assert sim.can_reach(bed, john)


class AskEpisode(Episode):
    """The first phase: over at once."""

    name = "ask"
    WINDOW = (time(0), time(23, 59))

    def done(self, state):
        return True


class AnswerEpisode(AskEpisode):
    """The second phase, after the pause the scheduler keeps between one actor's episodes."""

    name = "answer"


class AskAndAnswer(Scenario):
    name = "ask_and_answer"
    scenes = ("home",)
    actors = (Actor((PRESENT,)), Actor(name="robot"))
    episodes = (AskEpisode, AnswerEpisode)


def test_a_phase_follows_on_from_the_one_before_and_its_trace_runs_through_the_pause():
    sim = make_env("simple", 0, scenarios=(AskAndAnswer,))
    run = next(run for run in sim.env.director.runs if run.scenario.name == "ask_and_answer")
    ask, answer = run.episodes
    while ask.done_tick is None:
        sim.wait(1)
    sim.step(Action("say", text="between the phases"))
    while answer.done_tick is None:
        sim.wait(1)
    assert sim.robot in answer.ctx.actors
    assert [event for event in answer.previous.trace if event.name == "say" and event.args[0] == sim.robot]
