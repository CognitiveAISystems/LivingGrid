"""What an agent is configured to hold, reach and see: its hands, its reach and its sight, each a shape or an extent."""

from support import Action
from worlds import DOWN, RIGHT, UP, home

from livinggrid.household.catalog.scene import AgentRef
from livinggrid.household.model.agents import REACH, SIGHT, offsets


def configure(sim, **senses) -> None:
    sim.state.entities[sim.robot].predicates.update({REACH: senses.get("reach", "rect 3x2"), SIGHT: senses.get("sight", "cone 8")})


def test_a_shape_is_written_as_a_mapping():
    agent = AgentRef(name="robot", initial_room="kitchen", reach={"rect": [3, 3]}, sight={"cells": [[1, 0], [2, 0]]})
    assert (agent.reach, agent.sight) == ("rect 3x3", "cells 1,0 2,0")
    assert AgentRef(name="robot", initial_room="kitchen", sight="room").sight == "room"
    assert len(offsets("disc 5")) == 81


def test_an_agent_holds_as_many_things_as_it_has_hands():
    sim = home()
    octopus = sim.add_agent("octopus", (5, 4), hands=4)
    for item in ("mug", "fork", "plate", "book"):
        assert not sim.state.agent(octopus).hands_full
        sim.hold(item, agent_id=octopus)
    assert sim.state.agent(octopus).hands_full


def test_a_deeper_reach_touches_what_stands_three_cells_ahead():
    sim = home()
    sim.teleport((5, 4), UP)
    assert not sim.can_reach(sim.stove)
    configure(sim, reach="rect 3x3")
    assert sim.can_reach(sim.stove)


def test_a_disc_sees_behind_the_agent_but_not_through_a_wall():
    sim = home()
    behind = sim.spawn("mug", on=sim.table)
    lamp = sim.spawn("lamp", on=sim.nightstand)
    sim.teleport((5, 3), UP)
    assert not sim.sees(behind)
    configure(sim, sight="disc 5")
    assert sim.sees(behind)
    sim.teleport((9, 3), UP)
    assert not sim.sees(lamp)


def test_sight_passes_an_open_door_and_stops_at_a_closed_one():
    sim = home()
    mug = sim.spawn("mug", cell=(14, 3))
    sim.teleport((9, 3), RIGHT)
    assert sim.sees(sim.door)
    assert not sim.sees(mug)
    assert sim.run(Action("open", target=sim.lid(sim.door))).status == "succeeded"
    assert sim.sees(mug)


def test_a_room_view_sees_the_whole_room_and_no_further():
    sim = home()
    behind = sim.spawn("mug", on=sim.table)
    lamp = sim.spawn("lamp", on=sim.nightstand)
    sim.teleport((5, 3), UP)
    configure(sim, sight="room")
    assert sim.sees(behind)
    assert not sim.sees(lamp)
    assert lamp in sim.state.agent(sim.robot).perceived("house")


def test_a_view_of_listed_cells_sees_only_those():
    sim = home()
    ahead = sim.spawn("mug", cell=(7, 4))
    aside = sim.spawn("fork", cell=(5, 4))
    sim.teleport((5, 3), DOWN)
    configure(sim, sight="cells 1,2")
    assert sim.sees(ahead)
    assert not sim.sees(aside)
    configure(sim, sight="cells 1,0")
    assert sim.sees(aside)
    assert not sim.sees(ahead)
