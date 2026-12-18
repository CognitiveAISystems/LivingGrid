"""Intents: goals resolved into navigation and primitive actions over many ticks."""

from support import Action, Intent, micro_world
from worlds import home


def test_go_to_a_room_opens_the_door_on_the_way():
    sim = home()
    assert "open" not in sim.predicates(sim.lid(sim.door))
    assert sim.run(Intent("go_to", sim.room("bedroom"))).status == "succeeded"
    assert sim.rooms_of() == {"bedroom"}
    assert sim.predicates(sim.lid(sim.door))["open"] is True


def test_go_to_an_asset_ends_within_reach_of_it():
    sim = home()
    assert sim.run(Intent("go_to", sim.nightstand)).status == "succeeded"
    assert sim.can_reach(sim.nightstand)


def test_go_to_an_item_ends_within_reach_of_it():
    sim = home()
    ball = sim.spawn("ball", cell=(15, 5))
    lamp = sim.spawn("lamp", on=sim.nightstand)
    assert sim.run(Intent("go_to", ball)).status == "succeeded"
    assert sim.can_reach(ball)
    assert sim.run(Intent("go_to", lamp)).status == "succeeded"
    assert sim.can_reach(lamp)


def test_go_to_a_cell_ends_on_it():
    sim = home()
    assert sim.run(Intent("go_to", (14, 4))).status == "succeeded"
    assert sim.cell() == (14, 4)


def test_a_walled_off_room_is_not_reachable():
    sim = micro_world(rooms={"hall": (1, 1, 4, 4), "vault": (6, 1, 9, 4)}, robot=(2, 2))
    assert sim.run(Intent("go_to", sim.room("vault"))).reason == "not_reachable"


def test_an_opening_joins_rooms_without_a_door():
    sim = micro_world(rooms={"hall": (1, 1, 4, 4), "den": (6, 1, 9, 4)}, robot=(2, 2), openings=((5, 2),))
    assert sim.run(Intent("go_to", sim.room("den"))).status == "succeeded"
    assert sim.rooms_of() == {"den"}


def test_pickup_opens_the_container_the_item_is_in():
    sim = home()
    mug = sim.spawn("mug", on=sim.part(sim.cabinet, "top"))
    assert sim.run(Intent("pickup", mug)).status == "succeeded"
    assert sim.held() == [mug]
    assert sim.predicates(sim.lid(sim.cabinet))["open"] is True


def test_pickup_of_a_held_item_is_already_done():
    sim = home()
    mug = sim.hold("mug")
    assert sim.step(Intent("pickup", mug)).status == "succeeded"


def test_place_puts_the_held_item_on_an_asset():
    sim = home()
    mug = sim.hold("mug")
    assert sim.run(Intent("place", sim.table)).status == "succeeded"
    assert sim.held() == []
    assert sim.holder(mug) == sim.table
    assert sim.seen("placing", target=mug)


def test_place_puts_an_item_inside_another():
    sim = home()
    mug = sim.spawn("mug", on=sim.table)
    teabag = sim.hold("teabag")
    assert sim.run(Intent("place", mug)).status == "succeeded"
    assert sim.holder(teabag) == mug


def test_place_on_a_named_part():
    sim = home()
    drawer = sim.part(sim.nightstand, "drawer")
    book = sim.hold("book")
    assert sim.run(Intent("place", drawer)).status == "succeeded"
    assert sim.parent(book) == drawer
    assert sim.predicates(sim.lid(sim.nightstand))["open"] is True


def test_place_on_the_floor_in_front():
    sim = home()
    ball = sim.hold("ball")
    assert sim.run(Intent("place")).status == "succeeded"
    assert sim.room_of(ball) == sim.room("kitchen")
    assert sim.can_reach(ball)


def test_place_with_empty_hands_fails():
    sim = home()
    assert sim.step(Intent("place", sim.table)).reason == "precondition_failed"


def test_pickup_with_full_hands_puts_the_held_item_down_first():
    sim = home()
    cup = sim.hold("cup")
    mug = sim.spawn("mug", on=sim.counter)
    assert sim.run(Intent("pickup", mug)).status == "succeeded"
    assert sim.held() == [mug]
    assert sim.holder(cup) in sim.assets()


def test_give_hands_an_item_to_another_agent():
    sim = home()
    john = sim.add_agent("John", (9, 4))
    mug = sim.hold("mug")
    assert sim.run(Intent("give", mug, john)).status == "succeeded"
    assert sim.seen("give", target=mug)[0].args[1].position == john
    assert sim.held() == []
    assert mug in sim.held(john)


def test_give_fails_when_the_receiver_has_no_free_hand():
    sim = home()
    john = sim.add_agent("John", (7, 3), hands=1)
    sim.hold("cup", agent_id=john)
    mug = sim.hold("mug")
    sim.teleport((5, 3), 0)
    assert sim.step(Action("give", target=mug, position=john)).reason == "precondition_failed"


def test_switches_are_set_once():
    sim = home()
    assert sim.run(Intent("turn_on", sim.stove)).status == "succeeded"
    assert sim.predicates(sim.stove)["powered"] is True
    assert sim.step(Intent("turn_on", sim.stove)).status == "succeeded"
    assert len(sim.seen("turn_on")) == 1
    assert sim.run(Intent("turn_off", sim.stove)).status == "succeeded"
    assert "powered" not in sim.predicates(sim.stove)


def test_open_and_close_assets_and_items():
    sim = home()
    box = sim.spawn("box", on=sim.counter)
    assert sim.run(Intent("open", sim.fridge)).status == "succeeded"
    assert sim.predicates(sim.lid(sim.fridge))["open"] is True
    assert sim.run(Intent("close", sim.fridge)).status == "succeeded"
    assert "open" not in sim.predicates(sim.lid(sim.fridge))
    assert sim.run(Intent("open", box)).status == "succeeded"
    assert sim.predicates(sim.lid(box))["open"] is True
    assert sim.step(Intent("open", sim.stove)).reason == "precondition_failed"


def test_an_unknown_verb_is_unsupported():
    sim = home()
    assert sim.step(Intent("dance", sim.table)).reason == "unsupported_action"
