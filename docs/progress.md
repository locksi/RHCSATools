# Development progress

## Milestone 0: research and architecture (awaiting review)

1. **Implemented:** design documents, curriculum data (62 objectives, 97 proposed skills), and a
   validator that generates the coverage matrix.
2. **Files:** `README.md`, `CHANGELOG.md`, `docs/`, `curriculum/`, `tools/`,
   `requirements-tools.txt`, `.gitignore`. The repository had no commits before this.
3. **Works:** curriculum validation (duplicates, unknown references, uncovered objectives, cycles) and
   matrix generation. Nothing else is executable.
4. **Tests executed:** see [testing report](testing-report.md).
5. **Results:** 5 of 5 pass.
6. **Limitations:** designs are untested; no virtualization available in the development environment;
   exam duration and pass mark unverified; lab assumptions marked "verify".
7. **Outstanding:** Milestones 1 to 9.
8. **Verify it yourself:** compare `curriculum/objectives.yaml` with the official page, then run the
   commands in the README.
9. **Next:** Milestone 1 (foundation), then the proposed lab slice M1.5.

## Decisions needed from you

1. Approve moving the lab slice (M1.5) ahead of the learning engine?
2. What machine will host the labs, and does it pass the two checks in [roadmap](roadmap.md)?
3. Do you have RHEL 10 media?
4. Accept Django 5.2 LTS and deferring Redis and Celery?
5. Accept the mastery defaults, and unlocking dependants at "Independent"?
6. Target exam date, if any.
