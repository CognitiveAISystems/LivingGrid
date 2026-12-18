"""Kitchen mechanics: liquids, heat, and the ways food is prepared and cooked."""

from support import Action, Intent
from worlds import face, home

MINUTE = 60


def test_tea_from_tap_to_cup():
    sim = home()
    kettle = sim.spawn("kettle", on=sim.counter)
    teabag = sim.spawn("teabag", on=sim.counter)
    mug = sim.spawn("mug", on=sim.table)

    sim.run(Intent("pickup", kettle))
    assert sim.run(Intent("fill", sim.sink)).reason == "precondition_failed"
    sim.run(Intent("turn_on", sim.sink))
    assert sim.run(Intent("fill", sim.sink)).status == "succeeded"
    assert sim.predicates(kettle)["liquid"] == "water"
    sim.run(Intent("turn_off", sim.sink))

    sim.run(Intent("place", sim.counter))
    sim.run(Intent("turn_on", kettle))
    sim.wait_for("boiling", 4 * MINUTE, target=kettle)
    assert sim.predicates(kettle)["boiled"] is True
    assert sim.predicates(kettle)["temperature"] == "hot"
    assert "powered" not in sim.predicates(kettle)

    sim.run(Intent("pickup", kettle))
    assert sim.run(Intent("pour", mug)).status == "succeeded"
    assert "liquid" not in sim.predicates(kettle)
    assert (sim.predicates(mug)["liquid"], sim.predicates(mug)["boiled"], sim.predicates(mug)["temperature"]) == ("water", True, "hot")
    sim.run(Intent("place", sim.counter))

    sim.run(Intent("pickup", teabag))
    sim.run(Intent("place", mug))
    sim.wait_for("brewing", 4 * MINUTE, target=mug)
    assert sim.predicates(mug)["liquid"] == "tea"
    assert sim.predicates(teabag)["used"] is True

    assert sim.run(Intent("drink", mug)).status == "succeeded"
    assert sim.seen("drinking", target=mug)
    assert "liquid" not in sim.predicates(mug)
    assert sim.predicates(mug)["dirty"] is True


def test_a_kettle_in_hand_does_not_boil():
    sim = home()
    sim.hold("kettle", liquid="water", powered=True)
    sim.wait(5 * MINUTE)
    assert not sim.seen("boiling")


def fry_an_egg(sim, oiled: bool):
    """Crack an egg into a pan on the stove, light the stove; return (pan, egg contents)."""
    pan = sim.spawn("pan", on=sim.part(sim.stove, "burner"), coated="oil" if oiled else None)
    sim.hold("egg")
    face(sim, sim.stove)
    assert sim.run(Action("crack", target=sim.part(pan))).status == "succeeded"
    sim.run(Intent("place", sim.counter))
    sim.run(Intent("turn_on", sim.stove))
    return pan, sim.seen("cracking")[0].made[0]


def test_cracking_leaves_the_contents_in_the_pan_and_the_shell_in_hand():
    sim = home()
    pan = sim.spawn("pan", on=sim.part(sim.stove, "burner"))
    egg = sim.hold("egg")
    face(sim, sim.stove)
    assert sim.run(Action("crack", target=sim.part(pan))).status == "succeeded"
    contents, shell = sim.seen("cracking", agent=sim.robot)[0].made
    assert not sim.exists(egg)
    assert sim.holder(contents) == pan
    assert sim.predicates(contents)["cracked"] is True
    assert sim.held() == [shell]
    assert sim.name_of(shell) == "egg-shell"


def test_an_egg_fries_in_an_oiled_hot_pan_then_burns_if_left():
    sim = home()
    pan, egg = fry_an_egg(sim, oiled=True)
    sim.wait_for("drift", 11 * MINUTE, target=pan)
    assert sim.predicates(pan)["temperature"] == "hot"
    sim.wait_for("frying", 6 * MINUTE, target=pan)
    assert sim.predicates(egg)["fried"] is True
    assert sim.predicates(egg)["edible"] is True
    assert "coated" not in sim.predicates(pan)
    assert sim.seen("soiling", target=pan)
    assert sim.predicates(pan)["dirty"] is True
    sim.wait_for("burning", 11 * MINUTE, target=egg)
    assert sim.run(Intent("eat", egg)).reason == "precondition_failed"


def test_a_dry_pan_fries_nothing():
    sim = home()
    _, egg = fry_an_egg(sim, oiled=False)
    sim.wait_for("burning", 21 * MINUTE, target=egg)
    assert not sim.seen("frying")


def test_pouring_oil_coats_a_pan():
    sim = home()
    pan = sim.spawn("pan", on=sim.part(sim.stove, "burner"))
    sim.hold("oil")
    assert sim.run(Intent("pour", pan)).status == "succeeded"
    assert sim.predicates(pan)["coated"] == "oil"
    assert sim.run(Intent("pour", pan)).reason == "precondition_failed"


def test_eating_consumes_edible_food_only():
    sim = home()
    apple = sim.spawn("apple", on=sim.table)
    raw_egg = sim.spawn("egg", on=sim.table)
    assert sim.run(Intent("eat", raw_egg)).reason == "precondition_failed"
    assert sim.run(Intent("eat", apple)).status == "succeeded"
    assert sim.seen("eating", target=apple)
    assert not sim.exists(apple)


def test_a_tray_bakes_in_a_closed_lit_oven():
    sim = home()
    tray = sim.spawn("tray", on=sim.part(sim.oven, "shelf"))
    potato = sim.spawn("potato", on=tray)
    sim.run(Intent("turn_on", sim.oven))
    sim.wait_for("baking", 16 * MINUTE, target=tray)
    assert sim.predicates(potato)["baked"] is True
    assert sim.predicates(potato)["edible"] is True
    assert sim.predicates(potato)["temperature"] == "hot"


def test_an_open_oven_door_restarts_the_bake():
    sim = home()
    tray = sim.spawn("tray", on=sim.part(sim.oven, "shelf"))
    sim.spawn("potato", on=tray)
    sim.run(Intent("turn_on", sim.oven))
    sim.wait(10 * MINUTE)
    sim.run(Intent("open", sim.oven))
    sim.run(Intent("close", sim.oven))
    sim.wait(10 * MINUTE)
    assert not sim.seen("baking")
    sim.wait_for("baking", 6 * MINUTE)


def test_bread_is_sliced_then_toasted():
    sim = home()
    board = sim.spawn("cutting-board", on=sim.counter)
    bread = sim.spawn("bread", on=board)
    sim.hold("knife")
    face(sim, sim.counter)
    assert sim.run(Action("slice", target=bread)).status == "succeeded"
    slices = sim.seen("slicing", target=bread)[0].made
    assert len(slices) == 4
    assert all(sim.predicates(piece)["sliced"] is True and sim.holder(piece) == board for piece in slices)
    assert not sim.exists(bread)
    assert sim.run(Action("slice", target=slices[0])).reason == "precondition_failed"

    sim.run(Intent("place", sim.counter))
    sim.run(Intent("pickup", slices[0]))
    sim.run(Intent("place", sim.part(sim.toaster, "slot")))
    sim.run(Intent("turn_on", sim.toaster))
    sim.wait_for("toasting", 4 * MINUTE, target=sim.toaster)
    assert sim.predicates(slices[0])["toasted"] is True
    assert "powered" not in sim.predicates(sim.toaster)


def test_cutting_halves_an_item_once():
    sim = home()
    apple = sim.spawn("apple", on=sim.counter)
    sim.hold("knife")
    assert sim.run(Intent("cut", apple)).status == "succeeded"
    halves = sim.seen("cutting", target=apple)[0].made
    assert len(halves) == 2
    assert all("half" in sim.predicates(half) and sim.name_of(half) == "apple" for half in halves)
    assert sim.step(Intent("cut", halves[0])).status == "succeeded"
    assert len(sim.seen("cutting")) == 1


def test_cutting_needs_a_knife():
    sim = home()
    apple = sim.spawn("apple", on=sim.counter)
    assert sim.run(Intent("cut", apple)).reason == "precondition_failed"


def test_peeling_takes_the_skin_off_once():
    sim = home()
    potato = sim.spawn("potato", on=sim.counter)
    sim.hold("peeler")
    face(sim, sim.counter)
    assert sim.run(Action("peel", target=potato)).status == "succeeded"
    assert sim.predicates(potato)["peeled"] is True
    assert sim.run(Action("peel", target=potato)).reason == "precondition_failed"


def test_sprinkling_seasons_everything_on_a_part():
    sim = home()
    tray = sim.spawn("tray", on=sim.counter)
    potatoes = [sim.spawn("potato", on=tray), sim.spawn("potato", on=tray)]
    sim.hold("salt")
    face(sim, sim.counter)
    assert sim.run(Action("sprinkle", target=sim.part(tray))).status == "succeeded"
    assert all(sim.predicates(potato)["sprinkled"] == "salt" for potato in potatoes)
    assert sim.run(Action("sprinkle", target=sim.part(tray))).reason == "precondition_failed"


def test_sweeping_moves_a_share_of_a_part():
    sim = home()
    tray = sim.spawn("tray", on=sim.counter)
    plate = sim.spawn("plate", on=sim.counter)
    for _ in range(4):
        sim.spawn("potato", on=tray)
    face(sim, sim.counter)
    sweep = Action("sweep", target=sim.part(tray), position=sim.part(plate), share="half")
    assert sim.run(sweep).status == "succeeded"
    assert len(sim.contents(plate)) == 2
    assert len(sim.contents(tray)) == 2


def test_rice_is_poured_boiled_and_served_in_portions():
    sim = home()
    pot = sim.spawn("pot", on=sim.part(sim.stove, "burner"), liquid="water", temperature="hot")
    pack = sim.hold("pack", open=True)
    rice = sim.spawn("rice", on=pack)
    bowl = sim.spawn("bowl", on=sim.part(sim.sink, "top"))
    face(sim, sim.stove)
    assert sim.run(Action("pour", target=sim.part(pot))).status == "succeeded"
    assert sim.seen("pouring-loose", target=sim.part(pot))
    assert sim.holder(rice) == pot

    sim.run(Intent("turn_on", sim.stove))
    sim.wait_for("boiling", 13 * MINUTE, target=pot)
    assert sim.predicates(rice)["portions"] == 4
    assert sim.predicates(rice)["edible"] is True
    assert "liquid" not in sim.predicates(pot)
    sim.run(Intent("turn_off", sim.stove))

    sim.run(Intent("place", sim.counter))
    sim.hold("ladle")
    sim.teleport((4, 3), 3)
    scoop = Action("scoop", target=rice, position=sim.part(bowl))
    for remaining in (3, 2, 1):
        assert sim.run(scoop).status == "succeeded"
        assert sim.predicates(rice)["portions"] == remaining
    assert sim.run(scoop).status == "succeeded"
    assert len(sim.contents(bowl)) == 4
    assert not sim.exists(rice)
    assert "portions" not in sim.predicates(sim.contents(bowl)[0])


def test_a_loose_substance_is_never_picked_up():
    sim = home()
    bowl = sim.spawn("bowl", on=sim.counter)
    rice = sim.spawn("rice", on=bowl)
    assert sim.run(Intent("pickup", rice)).reason == "precondition_failed"


def test_a_fridge_cools_and_a_freezer_freezes():
    sim = home()
    apple = sim.spawn("apple", on=sim.part(sim.fridge, "top"))
    bread = sim.spawn("bread", on=sim.part(sim.fridge, "freezes"))
    sim.wait_for("drift", 11 * MINUTE, target=apple)
    sim.wait(121 * MINUTE)
    assert sim.predicates(apple)["temperature"] == "cold"
    assert sim.predicates(bread)["temperature"] == "frozen"


def test_food_taken_off_the_heat_cools_back_down():
    sim = home()
    pie = sim.spawn("pie", on=sim.table, temperature="hot")
    sim.wait_for("drift", 11 * MINUTE, target=pie)
    assert sim.predicates(pie)["temperature"] == "room"
