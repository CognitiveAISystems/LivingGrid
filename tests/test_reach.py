"""What a body can touch and see: containers, locks, walls, doorways, hands."""

from support import Action, Intent
from worlds import RIGHT, face, home


def test_a_closed_cabinet_hides_what_is_inside():
    sim = home()
    mug = sim.spawn("mug", on=sim.part(sim.cabinet, "top"))
    face(sim, sim.cabinet)
    assert sim.can_reach(sim.cabinet)
    assert not sim.can_reach(mug)
    assert sim.run(Action("open", target=sim.lid(sim.cabinet))).status == "succeeded"
    assert sim.can_reach(mug)
    assert sim.run(Action("close", target=sim.lid(sim.cabinet))).status == "succeeded"
    assert not sim.can_reach(mug)


def test_an_open_top_stays_reachable_while_the_drawers_are_shut():
    sim = home()
    on_top = sim.spawn("mug", on=sim.part(sim.counter, "top"))
    in_drawer = sim.spawn("fork", on=sim.part(sim.counter, "drawer"))
    face(sim, sim.counter)
    assert sim.can_reach(on_top)
    assert not sim.can_reach(in_drawer)


def test_a_closed_box_hides_its_contents_until_opened():
    sim = home()
    box = sim.spawn("box", on=sim.counter)
    book = sim.spawn("book", on=box)
    face(sim, sim.counter)
    assert sim.can_reach(box)
    assert not sim.can_reach(book)
    sim.run(Action("open", target=sim.lid(box)))
    assert sim.can_reach(book)


def test_a_locked_safe_opens_only_with_its_key():
    sim = home()
    safe = sim.add_asset("safe", (10, 6), properties=["keyed-lock"], lock_id="k1")
    face(sim, safe)
    assert sim.run(Action("open", target=sim.lid(safe))).reason == "precondition_failed"
    assert sim.step(Action("unlock", target=sim.lid(safe))).reason == "precondition_failed"
    sim.hold("keys", key_id="k1")
    assert sim.step(Action("unlock", target=sim.lid(safe))).status == "succeeded"
    assert "locked" not in sim.predicates(sim.lid(safe))
    assert sim.run(Action("open", target=sim.lid(safe))).status == "succeeded"
    assert sim.step(Action("lock", target=sim.lid(safe))).reason == "precondition_failed"
    sim.run(Action("close", target=sim.lid(safe)))
    assert sim.step(Action("lock", target=sim.lid(safe))).status == "succeeded"
    assert sim.predicates(sim.lid(safe))["locked"] is True


def test_nothing_is_reached_through_a_wall():
    sim = home()
    lamp = sim.spawn("lamp", on=sim.nightstand)
    sim.teleport((10, 1), RIGHT)
    assert not sim.can_reach(lamp)
    assert not sim.can_reach(sim.nightstand)


def test_nothing_is_reached_across_a_doorway():
    sim = home()
    ball = sim.spawn("ball", cell=(12, 3))
    sim.teleport((10, 3), RIGHT)
    assert not sim.can_reach(ball)
    assert sim.can_reach(sim.door)
    sim.run(Action("open", target=sim.lid(sim.door)))
    assert not sim.can_reach(ball)
    sim.teleport((11, 3), RIGHT)
    assert sim.can_reach(ball)


def test_a_held_item_is_always_within_reach():
    sim = home()
    mug = sim.hold("mug")
    assert sim.can_reach(mug)


def test_another_body_is_reached_only_when_faced():
    sim = home()
    john = sim.add_agent("John", (7, 3))
    sim.teleport((5, 3), RIGHT)
    assert sim.can_reach(john)
    sim.step(Action("turn_left"))
    assert not sim.can_reach(john)


def test_sight_stops_at_walls_and_closed_containers():
    sim = home()
    on_top = sim.spawn("mug", on=sim.part(sim.counter, "top"))
    in_drawer = sim.spawn("fork", on=sim.part(sim.counter, "drawer"))
    lamp = sim.spawn("lamp", on=sim.nightstand)
    face(sim, sim.counter)
    assert sim.sees(on_top)
    assert not sim.sees(in_drawer)
    assert not sim.sees(lamp)
    sim.step(Action("turn_left"))
    sim.step(Action("turn_left"))
    assert not sim.sees(on_top)


def test_going_to_a_container_does_not_open_it():
    sim = home()
    mug = sim.spawn("mug", on=sim.part(sim.cabinet, "top"))
    assert sim.run(Intent("go_to", sim.cabinet)).status == "succeeded"
    assert "open" not in sim.predicates(sim.lid(sim.cabinet))
    assert not sim.can_reach(mug)
