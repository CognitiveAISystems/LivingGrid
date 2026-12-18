"""Cleaning, appliances and the small physical contracts around the house."""

from support import Action, Intent
from worlds import home
from livinggrid.household.model.places import TIME
from livinggrid.household.transitions import heard_by
from livinggrid.household.transitions.wear import RINGS_AT

MINUTE = 60
HOUR = 60 * MINUTE


def soaped_sponge(sim):
    """Put a soaped sponge in the robot's hand."""
    return sim.hold("sponge", coated="soap")


def test_soap_is_poured_onto_a_sponge_and_wears_off():
    sim = home()
    sponge = sim.spawn("sponge", on=sim.part(sim.sink, "top"))
    sim.hold("dish-soap")
    assert sim.run(Intent("pour", sponge)).status == "succeeded"
    assert sim.predicates(sponge)["coated"] == "soap"
    sim.wait_for("soap_decay", 11 * MINUTE, target=sponge)
    assert "coated" not in sim.predicates(sponge)


def test_rubbing_with_a_soaped_sponge_washes_a_dirty_dish():
    sim = home()
    plate = sim.spawn("plate", on=sim.counter, dirty=True)
    clean = sim.spawn("bowl", on=sim.counter)
    sponge = soaped_sponge(sim)
    assert sim.step(Intent("rub", clean)).status == "succeeded"
    assert sim.run(Intent("rub", plate)).status == "succeeded"
    assert "dirty" not in sim.predicates(plate)
    assert sim.seen("rubbing", target=plate)
    assert sim.predicates(sponge)["coated"] == "soap"


def test_rubbing_without_soap_does_nothing():
    sim = home()
    plate = sim.spawn("plate", on=sim.counter, dirty=True)
    sim.hold("sponge")
    assert sim.run(Intent("rub", plate)).reason == "precondition_failed"
    assert sim.predicates(plate)["dirty"] is True


def test_washing_ones_own_face():
    sim = home()
    soaped_sponge(sim)
    assert sim.run(Intent("rub")).status == "succeeded"
    assert sim.seen("rubbing", target=sim.robot)


def test_cooked_food_soils_a_dish_and_raw_food_does_not():
    sim = home()
    plate = sim.spawn("plate", on=sim.table)
    bowl = sim.spawn("bowl", on=sim.table)
    egg = sim.spawn("egg", on=plate, fried=True)
    sim.spawn("apple", on=bowl)
    sim.wait(2)
    assert sim.seen("soiling", target=plate)
    assert sim.holder(egg) == plate
    assert sim.predicates(plate)["dirty"] is True
    assert "dirty" not in sim.predicates(bowl)


def test_a_dishwasher_cycle_locks_cleans_and_switches_off():
    sim = home()
    plate = sim.spawn("plate", on=sim.part(sim.dishwasher), dirty=True)
    sim.run(Intent("turn_on", sim.dishwasher))
    sim.wait_for("dishwasher_start", 3, target=sim.dishwasher)
    assert sim.predicates(sim.lid(sim.dishwasher))["locked"] is True
    assert sim.run(Intent("open", sim.dishwasher)).reason == "precondition_failed"
    assert sim.run(Intent("turn_off", sim.dishwasher)).reason == "precondition_failed"
    sim.wait_for("dishwasher_cycle", 2 * HOUR + 5, target=sim.dishwasher)
    assert "dirty" not in sim.predicates(plate)
    assert "locked" not in sim.predicates(sim.lid(sim.dishwasher))
    assert "powered" not in sim.predicates(sim.dishwasher)


def test_a_laundry_cycle_cleans_the_load_and_uses_up_the_pod():
    sim = home()
    drum = sim.part(sim.washer)
    towel = sim.spawn("towel", on=drum, dirty=True)
    pod = sim.spawn("laundry-pod", on=drum)
    sim.run(Intent("turn_on", sim.washer))
    sim.wait_for("laundry_start", 3, target=sim.washer)
    sim.wait_for("laundry_cycle", 2 * HOUR + 5, target=sim.washer)
    assert "dirty" not in sim.predicates(towel)
    assert not sim.exists(pod)
    assert "powered" not in sim.predicates(sim.washer)


def test_a_laundry_cycle_needs_a_pod_and_stops_when_opened():
    sim = home()
    drum = sim.part(sim.washer)
    towel = sim.spawn("towel", on=drum, dirty=True)
    sim.run(Intent("turn_on", sim.washer))
    sim.wait(5)
    assert not sim.seen("laundry_start")
    pod = sim.spawn("laundry-pod", on=drum)
    sim.wait_for("laundry_start", 3)
    sim.predicates(sim.lid(sim.washer))["open"] = True
    sim.wait(2 * HOUR + 5)
    assert not sim.seen("laundry_cycle")
    assert sim.predicates(towel)["dirty"] is True
    assert sim.exists(pod)


def test_a_spill_is_wiped_up_with_a_rag_and_never_picked_up():
    sim = home()
    spill = sim.spawn("spill", cell=(5, 4))
    sim.teleport((5, 3), 1)
    assert sim.run(Action("pickup", target=spill)).reason == "precondition_failed"
    assert sim.run(Action("rub", target=spill)).reason == "precondition_failed"
    sim.hold("rag")
    assert sim.run(Action("rub", target=spill)).status == "succeeded"
    assert sim.seen("absorbing", target=spill)
    assert not sim.exists(spill)


def test_sharp_debris_is_brushed_into_a_container():
    sim = home()
    shard = sim.spawn("shard", cell=(5, 4))
    dustpan = sim.spawn("dustpan", cell=(4, 4))
    sim.teleport((5, 3), 1)
    assert sim.run(Action("pickup", target=shard)).reason == "precondition_failed"
    sim.hold("brush")
    sweep = Action("sweep", target=shard, position=dustpan)
    assert sim.run(sweep).status == "succeeded"
    assert sim.seen("debris-sweeping", target=shard)
    assert sim.holder(shard) == dustpan


def test_vacuuming_a_room_needs_a_running_vacuum_cleaner_inside_it():
    sim = home()
    vacuum = sim.hold("vacuum-cleaner")
    assert sim.step(Intent("vacuum", sim.room("bedroom"))).reason == "precondition_failed"
    sim.run(Intent("turn_on", vacuum))
    started = sim.tick()
    assert sim.run(Intent("vacuum", sim.room("bedroom"))).status == "succeeded"
    assert sim.seen("vacuuming", target=sim.room("bedroom"))
    assert "bedroom" in sim.rooms_of()
    assert sim.tick() - started > 60


def test_a_printer_moves_one_sheet_from_feed_to_tray():
    sim = home()
    feed = sim.part(sim.printer, "paper-feed")
    tray = sim.part(sim.printer, "print-tray")
    sim.run(Intent("turn_on", sim.printer))
    sim.wait(5)
    assert not sim.seen("print_cycle")
    sheets = [sim.spawn("paper", on=feed), sim.spawn("paper", on=feed)]
    sim.wait_for("print_cycle", 70, target=sim.printer)
    assert len(sim.contents(tray)) == 1
    assert sim.contents(tray)[0] in sheets
    assert len(sim.contents(feed)) == 1
    assert "powered" not in sim.predicates(sim.printer)


def test_a_humidifier_runs_its_tank_dry():
    sim = home()
    humidifier = sim.spawn("humidifier", on=sim.nightstand, liquid="water", powered=True)
    sim.wait_for("humidifier_running", HOUR + 5, target=humidifier)
    assert "liquid" not in sim.predicates(humidifier)


def test_watered_soil_is_moist_then_dries_out():
    sim = home()
    plant = sim.spawn("potted-plant", on=sim.table)
    can = sim.hold("watering-can", liquid="water")
    assert sim.run(Intent("pour", plant)).status == "succeeded"
    assert sim.predicates(plant)["soil"] == "moist"
    assert "liquid" not in sim.predicates(can)
    sim.wait_for("soil_drying", 31 * MINUTE, target=plant)
    assert sim.predicates(plant)["soil"] == "dry"


def test_inspecting_reads_an_items_label():
    sim = home()
    labelled = sim.spawn("medicine", on=sim.counter, label="take two daily")
    blank = sim.spawn("box", on=sim.counter)
    assert sim.run(Intent("inspect", labelled)).status == "succeeded"
    assert sim.seen("inspecting", target=labelled)
    assert sim.predicates(labelled)["label"] == "take two daily"
    assert sim.run(Intent("inspect", blank)).status == "succeeded"
    assert sim.seen("inspecting", target=blank)
    assert "label" not in sim.predicates(blank)


def test_a_kitchen_timer_rings_once_when_due():
    sim = home()
    timer = sim.spawn("kitchen-timer", on=sim.counter, **{RINGS_AT: TIME.of(sim.state.outdoors.entity) + 10})
    sim.wait(30)
    alarms = sim.seen("kitchen_timer", target=timer)
    assert len(alarms) == 1
    assert heard_by(sim.env.state, alarms[0]) == (sim.robot,)
