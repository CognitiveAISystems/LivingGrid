"""Hand-built scenes the feature tests run in."""

from support import Sim, micro_world

UP, RIGHT, DOWN, LEFT = 3, 0, 1, 2


def home() -> Sim:
    """A kitchen joined by a door to a bedroom; assets line the top and bottom walls."""
    sim = micro_world(
        rooms={"kitchen": (1, 1, 10, 6), "bedroom": (12, 1, 17, 6)},
        robot=(5, 3),
        doors=((11, 3),),
    )
    sim.door = sim.assets("door")[0]
    sim.counter = sim.add_asset("countertop", (1, 1), w=2)
    sim.sink = sim.add_asset("sink", (3, 1), w=2)
    sim.stove = sim.add_asset("stove", (5, 1))
    sim.oven = sim.add_asset("oven", (6, 1))
    sim.fridge = sim.add_asset("fridge", (7, 1), w=2)
    sim.toaster = sim.add_asset("toaster", (9, 1))
    sim.cabinet = sim.add_asset("cabinet", (1, 6))
    sim.dishwasher = sim.add_asset("dishwasher", (2, 6))
    sim.washer = sim.add_asset("washing-machine", (3, 6))
    sim.table = sim.add_asset("table", (5, 6), w=2)
    sim.ashcan = sim.add_asset("ashcan", (8, 6))
    sim.printer = sim.add_asset("printer", (9, 6))
    sim.nightstand = sim.add_asset("nightstand", (12, 1))
    sim.bed = sim.add_asset("bed", (16, 1), w=2, h=2)
    sim.chair = sim.add_asset("chair", (12, 6))
    return sim


def face(sim: Sim, asset_id: int) -> None:
    """Stand the robot two cells off an asset on the top or bottom wall, facing it."""
    x, y = min(sim.footprint(asset_id))
    if y == 1:
        sim.teleport((x, 3), UP)
    else:
        sim.teleport((x, 4), DOWN)
