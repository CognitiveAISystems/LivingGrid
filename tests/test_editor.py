"""A drawn house stands in for the procedural one: its rooms, doorways and furniture come out where they were drawn."""

from support import LivingGrid

from livinggrid.editor import DrawnHouse
from livinggrid.generation import Generator


def test_a_drawn_house_is_built_as_drawn(tmp_path):
    env = LivingGrid("simple")
    DrawnHouse.of(env.reset(seed=0)).save(tmp_path / "house.pkl")
    house = DrawnHouse.load(tmp_path / "house.pkl")
    env.generator = Generator(house, house)
    state = env.reset(seed=1)
    assert DrawnHouse.of(state) == house
