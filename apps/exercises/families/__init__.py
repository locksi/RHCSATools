"""The exercise families and the only way to create an exercise: family, level, scenario, seed."""
import secrets

from . import accounts, lvm, permissions, running, scripting, tools
from .base import LEVELS, Exercise

FAMILIES = {
    tools.KEY: tools,
    permissions.KEY: permissions,
    lvm.KEY: lvm,
    accounts.KEY: accounts,
    running.KEY: running,
    scripting.KEY: scripting,
}

__all__ = ["FAMILIES", "LEVELS", "Exercise", "generate", "generate_named", "new_variation"]


def generate(family: str, level: int, scenario: str, seed: int) -> Exercise:
    module = FAMILIES[family]
    if scenario not in module.SCENARIOS[level]:
        raise KeyError(scenario)
    return module.generate(level, scenario, seed)


def generate_named(reference: str, seed: int = 1) -> Exercise:
    """From "family/scenario", as lessons refer to it."""
    family, _, scenario = reference.partition("/")
    level = next(n for n, names in FAMILIES[family].SCENARIOS.items() if scenario in names)
    return generate(family, level, scenario, seed)


def new_variation(family: str, level: int, previous: Exercise | None = None) -> Exercise:
    """A different problem: another scenario where there is one, and different values."""
    scenarios = list(FAMILIES[family].SCENARIOS[level])
    if previous and len(scenarios) > 1 and previous.scenario_key in scenarios:
        scenarios.remove(previous.scenario_key)
    while True:
        exercise = generate(family, level, secrets.choice(scenarios), secrets.randbelow(2 ** 31))
        if previous is None or (exercise.title, exercise.requirements) != (previous.title, previous.requirements):
            return exercise
