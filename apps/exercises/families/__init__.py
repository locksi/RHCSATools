"""The exercise families and the only way to create an exercise: family, level, scenario, seed."""
import secrets

from . import lvm, permissions
from .base import LEVELS, Exercise

FAMILIES = {permissions.KEY: permissions, lvm.KEY: lvm}

__all__ = ["FAMILIES", "LEVELS", "Exercise", "generate", "new_variation"]


def generate(family: str, level: int, scenario: str, seed: int) -> Exercise:
    module = FAMILIES[family]
    if scenario not in module.SCENARIOS[level]:
        raise KeyError(scenario)
    return module.generate(level, scenario, seed)


def new_variation(family: str, level: int, previous: Exercise | None = None) -> Exercise:
    """A different problem: another scenario where there is one, and different values."""
    scenarios = list(FAMILIES[family].SCENARIOS[level])
    if previous and len(scenarios) > 1 and previous.scenario_key in scenarios:
        scenarios.remove(previous.scenario_key)
    while True:
        exercise = generate(family, level, secrets.choice(scenarios), secrets.randbelow(2 ** 31))
        if previous is None or (exercise.title, exercise.requirements) != (previous.title, previous.requirements):
            return exercise
