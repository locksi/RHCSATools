"""Every exercise scenario on a real guest: prepared as described, not passed at the start, and passed after
its reference solution, as judged by the application's own grader (job, lab service, guest agent, restart).

The commands travel through the lab service's console relay, the path the browser terminal uses, and run in
student's login shell. Choose scenarios with -k: all of them take many hours.
"""
import base64

import pytest

from apps.exercises.families import FAMILIES

from .test_grading_real import Guest, guest  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.virtualization]
EVERY = [(key, level, scenario) for key, module in FAMILIES.items()
         for level, names in module.SCENARIOS.items() for scenario in names]
SUDOERS = "/etc/sudoers.d/zz-runner"


def as_student(g: Guest, commands):
    """Run the commands as student, with sudo asking for no password only meanwhile."""
    body = base64.b64encode(("set -eo pipefail\n" + "\n".join(commands) + "\n").encode()).decode()
    g.run("rm -f /tmp/runner.b64")
    for start in range(0, len(body), 1000):  # a terminal line has a length limit
        g.run(f"echo {body[start:start + 1000]} >> /tmp/runner.b64")
    g.run("base64 -d /tmp/runner.b64 > /tmp/runner.sh && chmod 644 /tmp/runner.sh",
          f"echo 'Defaults:%wheel !authenticate' > {SUDOERS} && chmod 440 {SUDOERS}")
    try:
        # Output goes to a file: nothing at the far end of this console answers a program's terminal queries,
        # and flatpak waits for the answer.
        g.run("(cd /home/student && runuser -l student -c 'bash -l /tmp/runner.sh' < /dev/null > /tmp/runner.log 2>&1)"
              " || { tail -n 20 /tmp/runner.log; false; }")
    finally:
        g.run(f"rm -f {SUDOERS} /tmp/runner.sh /tmp/runner.b64")


@pytest.mark.parametrize("family,level,scenario", EVERY, ids=[f"{f}-{lv}-{s}" for f, lv, s in EVERY])
def test_scenario(guest, family, level, scenario):  # noqa: F811
    g = guest(family, level, scenario)
    g.untouched()
    as_student(g, g.exercise.reference)
    g.passes("reference")
