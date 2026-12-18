"""Scene generation: every configured scene builds a consistent, walkable home or office."""

from support import Intent, generation_warnings, make_env


def test_a_scene_generates_with_its_rooms_assets_and_people():
    sim = make_env("simple", 0)
    assert len(sim.rooms()) >= 5
    assert len(sim.assets()) >= 30
    assert len(sim.items()) >= 50
    assert sim.agents()[0] == sim.robot
    assert all(sim.person(agent) for agent in sim.agents()[1:])


def test_the_declared_inventory_fits_the_scene():
    assert not generation_warnings("simple", 0)


def test_every_item_hangs_off_something_that_exists():
    sim = make_env("simple", 0)
    for item in sim.items():
        assert sim.exists(sim.parent(item)) or sim.state.object(item).floor_cell is not None, item
    for asset in sim.assets():
        for part in sim.parts(asset):
            assert sim.parent(part) == asset


def test_sampled_assets_can_be_walked_up_to():
    sim = make_env("simple", 0)
    assets = [asset for asset in sim.assets() if sim.name_of(asset) != "door"]
    for asset in assets[:: max(1, len(assets) // 6)]:
        assert sim.run(Intent("go_to", asset), max_ticks=600).status == "succeeded", asset
        assert sim.can_reach(asset)


def test_the_simple_home_has_a_working_kitchen_and_a_resident():
    sim = make_env("simple", 0)
    types = {sim.name_of(asset) for asset in sim.assets()}
    assert {"fridge", "oven", "dishwasher", "toaster", "table", "bed", "sofa", "door"} <= types
    assert [sim.person(agent) for agent in sim.agents()[1:]] == ["John"]
    assert {"kitchen", "bedroom", "bathroom", "living-room", "entryway"} == set(sim.rooms())


def test_doors_stand_between_rooms():
    sim = make_env("simple", 0)
    assert sim.run(Intent("go_to", sim.room("bathroom")), max_ticks=600).status == "succeeded"
    assert "bathroom" in sim.rooms_of()
