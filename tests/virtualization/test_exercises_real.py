"""Every exercise scenario on a real guest: prepared as described, unsolved at the start,
solved by its reference solution, according to its own checks.

The commands travel through the lab service's console relay, the path the browser terminal uses.
"""
import pytest

from apps.exercises import services
from apps.exercises.families import FAMILIES
from apps.labs.providers import get_provider
from apps.labs.providers.base import VMRef

from .console import Console

pytestmark = [pytest.mark.django_db, pytest.mark.virtualization]
EVERY = [(key, level, scenario) for key, module in FAMILIES.items()
         for level, names in module.SCENARIOS.items() for scenario in names]
SEED = 7


def failing(console, checks):
    return [what for what, check in checks if console.run(check)[0] != 0]


@pytest.mark.parametrize("family,level,scenario", EVERY, ids=[f"{f}-{lv}-{s}" for f, lv, s in EVERY])
def test_scenario(user, curriculum, real_provider, family, level, scenario):
    attempt = services.start(user, "independent", family, level, scenario=scenario, seed=SEED)
    assert attempt.setup_state == "ready", attempt.setup_detail
    exercise = services.exercise_for(attempt)
    lab = attempt.lab
    print(f"\n  {family} L{level} {scenario}: machine ready, {lab.environment_label}", flush=True)
    console = Console.over(get_provider().open_console(VMRef(str(lab.id), "server"), "serial"))
    try:
        console.login("root", lab.login_password, timeout=600)
        before = failing(console, exercise.verify)
        assert before, "the exercise is already solved before the learner does anything"
        for command in exercise.reference:
            status, output = console.run(command, timeout=600)
            assert status == 0, f"{command}: {output}"
        assert failing(console, exercise.verify) == [], "the reference solution does not satisfy the checks"
        print(f"  unsolved at start ({len(before)}/{len(exercise.verify)} checks failed), solved by the reference",
              flush=True)
    finally:
        console.close()
    services.end(user, attempt, done=True)
