"""A simulated day in every scene: the routines run, and each one still reaches its goal.

    python tests/test_full_day.py   # record the baseline this test compares against
"""

import json
from pathlib import Path

import pytest

from support import make_env

BASELINE = Path(__file__).with_name("baseline_routines.json")
SCENES = (("simple", 0), ("big", 0), ("office", 2))
MINUTES_PER_DAY = 24 * 60


def live_a_day(scene: str, seed: int) -> dict[str, dict]:
    """Run one day, checking each minute that nobody acts in two episodes at once."""
    sim = make_env(scene, seed)
    for _ in range(MINUTES_PER_DAY):
        sim.wait(60)
        cast = [actor for actors in sim.busy_actors() for actor in actors]
        assert len(cast) == len(set(cast)), cast
        sim.events.clear()
    return {row["scenario"]: {"starts": row["starts"], "successes": row["successes"]} for row in sim.routine_results()}


@pytest.mark.parametrize(("scene", "seed"), SCENES)
def test_every_routine_that_succeeded_before_still_succeeds(scene, seed):
    baseline = json.loads(BASELINE.read_text())[scene]
    results = live_a_day(scene, seed)
    assert set(results) == set(baseline)
    lost = sorted(name for name, row in baseline.items() if row["successes"] and not results[name]["successes"])
    assert not lost


if __name__ == "__main__":
    BASELINE.write_text(json.dumps({scene: live_a_day(scene, seed) for scene, seed in SCENES}, indent=1))
    print(BASELINE.read_text())
