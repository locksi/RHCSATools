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
    others: dict = field(repr=False, default_factory=dict)  # further machine: its starting state
    minutes: int = 20  # a planning estimate for a learner who knows the topic
    recovery: str = "Use Reset: it builds a clean machine and prepares the same problem again."
    console: bool = False  # needs the boot menu or the console itself
    parts: tuple = field(repr=False, default=())  # the tasks of a composite (mock exam) exercise
    # For the test suite: other correct solutions, and wrong or partial ones with what must then fail.
    alternatives: tuple = field(repr=False, default=())  # (label, commands)
    wrong: tuple = field(repr=False, default=())  # (label, commands, prefixes of the keys that must fail)

    def __post_init__(self):
        if self.constraints:
            return
        # Every exercise says what the grader holds it to, taken from its own checks.
        stated = ["The machine's resulting state is judged, not which commands you used."]
        if self.checks and self.needs_reboot:
            stated.append("The result must still hold after a restart.")
        object.__setattr__(self, "constraints", tuple(stated))

    @property
    def probe(self) -> dict:
        return probe_for(self.checks)

    @property
    def needs_reboot(self) -> bool:
        return any(c.stage == REBOOT for c in self.checks)


def complete_solution(reference) -> str:
    return "One correct solution:\n" + "\n".join(reference)


def early(reference, drop=1):
    """The plainest partial solution: everything except the last step. It must not pass."""
    return (("stopped before the last step", tuple(reference[:-drop]), ()),)
