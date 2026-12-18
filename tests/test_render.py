"""The picture of a scene and the inspector that names what is on a cell."""

from support import Action
from worlds import RIGHT, home

TILE = 32


def test_a_scene_draws_walls_floor_and_the_robot():
    sim = home()
    picture = sim.picture()
    assert picture.get_size() == (19 * TILE, 8 * TILE)
    wall = picture.get_at((0, 0))
    floor = picture.get_at((14 * TILE + 16, 4 * TILE + 16))
    robot = picture.get_at((5 * TILE + 16, 3 * TILE + 16))
    assert len({tuple(wall), tuple(floor), tuple(robot)}) == 3


def test_an_opened_door_changes_the_picture():
    sim = home()
    before = sim.picture().get_at((11 * TILE + 16, 3 * TILE + 16))
    sim.teleport((10, 3), RIGHT)
    assert sim.run(Action("open", target=sim.lid(sim.door))).status == "succeeded"
    assert sim.picture().get_at((11 * TILE + 16, 3 * TILE + 16)) != before


def test_the_inspector_lists_what_lies_in_the_open():
    sim = home()
    mug = sim.spawn("mug", on=sim.part(sim.counter, "top"))
    fork = sim.spawn("fork", on=sim.part(sim.counter, "drawer"))
    crumb = sim.spawn("mug", cell=(5, 4))
    lines = sim.tooltip((1, 1))
    assert str(sim.counter) in lines
    assert str(mug) in lines
    assert str(fork) not in lines
    assert sim.tooltip((5, 4))[:2] == ["floor:", str(crumb)]
