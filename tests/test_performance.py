"""How fast the world runs: the simple home lives a stretch of its morning within a budget of wall time."""

import time

from support import make_env

# Wall seconds ten simulated minutes of the simple home may take: about twice what they take now.
BUDGET = 0.6


def test_ten_minutes_of_the_simple_home_run_within_budget():
    sim = make_env("simple", 0)
    started = time.perf_counter()
    sim.wait(10 * 60)
    elapsed = time.perf_counter() - started
    assert elapsed < BUDGET, f"{elapsed:.2f}s"
