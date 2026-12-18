"""The tick: timed actions, action results, determinism, save and restore."""

from support import Action, make_env
from worlds import LEFT, face, home


def test_timed_action_runs_for_its_duration():
    sim = home()
    mug = sim.spawn("mug", on=sim.counter)
    face(sim, sim.counter)
    results = [sim.step(Action("pickup", target=mug)).status for _ in range(21)]
    assert results == ["running"] * 20 + ["succeeded"]
    assert sim.held() == [mug]
    assert sim.seen("picking", target=mug)


def test_waiting_keeps_a_timed_action_going():
    sim = home()
    mug = sim.spawn("mug", on=sim.counter)
    face(sim, sim.counter)
    sim.step(Action("pickup", target=mug))
    sim.wait(20)
    assert sim.held() == [mug]


def test_another_command_abandons_a_timed_action():
    sim = home()
    mug = sim.spawn("mug", on=sim.counter)
    face(sim, sim.counter)
    for _ in range(5):
        sim.step(Action("pickup", target=mug))
    sim.step(Action("turn_left"))
    assert sim.direction() == LEFT
    sim.wait(30)
    assert sim.held() == []
    assert not sim.seen("picking")


def test_action_results_name_why_they_failed():
    sim = home()
    mug = sim.spawn("mug", on=sim.counter)
    cup = sim.spawn("cup", on=sim.counter)
    far = sim.spawn("mug", on=sim.nightstand)
    face(sim, sim.counter)
    assert sim.step(Action("juggle")).reason == "unsupported_action"
    assert sim.step(Action("pickup", target=far)).reason == "not_reachable"
    assert sim.step(Action("pickup", target=sim.counter)).reason == "precondition_failed"
    assert sim.run(Action("pickup", target=mug)).status == "succeeded"
    assert sim.step(Action("pickup", target=cup)).reason == "hands_full"


def test_events_carry_the_tick_they_happened_on():
    sim = home()
    before = sim.tick()
    sim.step(Action("turn_left"))
    assert sim.seen("turn_left")[0].tick == before
    assert sim.tick() == before + 1


def test_same_seed_gives_the_same_run():
    first, second = make_env("simple", 3, fresh=True), make_env("simple", 3, fresh=True)
    assert first.snapshot() == second.snapshot()
    first.wait(600)
    second.wait(600)
    assert first.events == second.events
    assert first.snapshot() == second.snapshot()


def test_different_seeds_give_different_scenes():
    assert make_env("simple", 3).snapshot() != make_env("simple", 4).snapshot()


def test_a_restored_save_continues_the_same_run():
    original = make_env("simple", 3)
    original.wait(300)
    restored = original.saved_copy()
    assert restored.snapshot() == original.snapshot()
    original.events.clear()
    original.wait(300)
    restored.wait(300)
    assert restored.events == original.events
    assert restored.snapshot() == original.snapshot()
