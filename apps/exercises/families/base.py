"""What an exercise is. Everything here is generated on the server from a seed.

`reference` and `verify` are trusted solutions and checks. They are used by the
test suite (and later the grader) and must never reach the browser: the only
route to the learner is through hint level 5, after confirmation.
"""
from dataclasses import dataclass, field

from ..checks import REBOOT, probe_for

LEVELS = {1: "Level 1: direct configuration", 2: "Level 2: constraints", 3: "Level 3: troubleshooting"}


@dataclass(frozen=True)
class Prompt:
    key: str
    question: str
    model_answer: str
    rubric: tuple[str, ...]


@dataclass(frozen=True)
class Exercise:
    family: str
    level: int
    scenario_key: str
    seed: int
    title: str
    scenario: str
    requirements: tuple[str, ...]
    constraints: tuple[str, ...]
    difficulty: str
    learning: tuple[str, ...]  # learning objectives, in words
    skills: tuple[str, ...]
    prediction: str
    hints: tuple[str, ...]  # five, from conceptual direction to the complete solution
    concept: str  # the mechanism, shown on request
    prompts: tuple[Prompt, ...]
    template: str  # lab topology
    requires: tuple[str, ...]  # commands the guest must have
    packages: tuple[str, ...]
    setup: dict = field(repr=False, default_factory=dict)
    reference: tuple[str, ...] = field(repr=False, default=())
    verify: tuple[tuple[str, str], ...] = field(repr=False, default=())  # (what, shell test run as root)
    diagram: dict = field(default_factory=dict)
    example: str = ""  # a worked example with other names and values, offered in guided mode
    manuals: tuple[str, ...] = ()  # manual pages worth reading, listed in guided mode
    checks: tuple = field(repr=False, default=())  # graded requirements; server-side only

    @property
    def probe(self) -> dict:
        return probe_for(self.checks)

    @property
    def needs_reboot(self) -> bool:
        return any(c.stage == REBOOT for c in self.checks)


def complete_solution(reference) -> str:
    return "One correct solution:\n" + "\n".join(reference)
