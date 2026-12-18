"""Bodies: movement, stations, posture, presence, voice and how far sound carries."""

from support import Action, Intent, micro_world
from worlds import DOWN, LEFT, RIGHT, UP, home
from livinggrid.household.model.agents import FALLEN, POSTURE
from livinggrid.household.transitions import heard_by


def test_turning_cycles_through_the_four_directions():
    sim = home()
    seen = []
    for _ in range(4):
        sim.step(Action("turn_right"))
        seen.append(sim.direction())
    assert seen == [DOWN, LEFT, UP, RIGHT]


def test_moving_forward_stops_at_walls_and_assets():
    sim = home()
    sim.teleport((5, 2), UP)
    assert sim.step(Action("move_forward")).reason == "not_reachable"
    sim.teleport((10, 5), RIGHT)
    assert sim.step(Action("move_forward")).reason == "not_reachable"
    sim.teleport((5, 3), RIGHT)
    assert sim.step(Action("move_forward")).status == "succeeded"
    assert sim.cell() == (6, 3)


def test_another_body_blocks_the_way():
    sim = home()
    john = sim.add_agent("John", (6, 3))
    sim.teleport((5, 3), RIGHT)
    assert sim.step(Action("move_forward")).reason == "blocked"
    assert sim.cell() == (5, 3)
    assert sim.cell(john) == (6, 3)


def test_a_closed_door_blocks_until_opened():
    sim = home()
    sim.teleport((10, 3), RIGHT)
    assert sim.step(Action("move_forward")).reason == "not_reachable"
    sim.run(Action("open", target=sim.lid(sim.door)))
    assert sim.step(Action("move_forward")).status == "succeeded"
    assert sim.rooms_of() == {"kitchen", "bedroom"}


def test_occupying_a_station_puts_the_body_on_it():
    sim = home()
    assert sim.run(Intent("occupy", sim.chair)).status == "succeeded"
    seat = sim.part(sim.chair, "seat")
    assert sim.seen("occupy", target=seat)
    assert sim.predicates(sim.robot)["occupies"] == seat
    assert sim.cell() in sim.footprint(sim.chair)
    assert sim.step(Intent("occupy", sim.chair)).status == "succeeded"
    assert sim.run(Intent("vacate")).status == "succeeded"
    assert "occupies" not in sim.predicates(sim.robot)
    assert sim.cell() not in sim.footprint(sim.chair)


def test_walking_off_a_station_vacates_it():
    sim = home()
    sim.run(Intent("occupy", sim.chair))
    assert sim.run(Intent("go_to", sim.room("kitchen"))).status == "succeeded"
    assert "occupies" not in sim.predicates(sim.robot)


def test_a_taken_station_cannot_be_occupied():
    sim = home()
    john = sim.add_agent("John", (12, 6))
    assert sim.cell(john) in sim.footprint(sim.chair)
    assert sim.step(Intent("occupy", sim.chair)).reason == "precondition_failed"


def test_a_fallen_body_can_only_use_its_voice():
    sim = home()
    POSTURE.set(sim.env.state.entities[sim.robot], FALLEN)
    assert sim.step(Action("turn_left")).reason == "precondition_failed"
    assert sim.step(Action("say", text="help")).status == "succeeded"


def test_leaving_and_arriving_changes_presence():
    sim = home()
    assert sim.run(Intent("leave")).status == "succeeded"
    assert not sim.present(sim.robot)
    assert sim.seen("leave")
    assert sim.run(Intent("arrive", room="bedroom")).status == "succeeded"
    assert sim.present(sim.robot) is True
    assert sim.rooms_of() == {"bedroom"}


def three_rooms():
    """hall — den — attic in a row, joined by doors; one listener in each."""
    sim = micro_world(
        rooms={"hall": (1, 1, 4, 4), "den": (6, 1, 9, 4), "attic": (11, 1, 14, 4)},
        robot=(2, 2),
        doors=((5, 2), (10, 2)),
    )
    sim.near = sim.add_agent("Ann", (3, 3))
    sim.next_door = sim.add_agent("Ben", (7, 3))
    sim.far = sim.add_agent("Cat", (12, 3))
    return sim


def test_speech_is_heard_in_the_speakers_room():
    sim = three_rooms()
    sim.step(Action("say", text="hello"))
    said = sim.seen("say", agent=sim.robot)[0]
    assert said.args[1].text == "hello"
    assert heard_by(sim.env.state, said) == (sim.near,)


def test_saying_to_someone_walks_until_they_can_hear():
    sim = three_rooms()
    assert sim.run(Intent("say", receiver=sim.far, text="hi")).status == "succeeded"
    said = sim.seen("say")[0]
    assert said.args[1].target == sim.far
    assert sim.far in heard_by(sim.env.state, said)
    assert "attic" in sim.rooms_of()


def test_an_activity_occupies_the_body_for_its_duration():
    sim = home()
    book = sim.hold("book")
    started = sim.tick()
    assert sim.run(Intent("use", book)).status == "succeeded"
    assert sim.seen("reading", target=book)
    assert sim.tick() - started == 20 * 60 + 1
