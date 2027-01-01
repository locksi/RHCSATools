# Learning design (proposed)

All thresholds are configurable instructional defaults, not validated predictors of passing.

## Built in 1E

Where this differs from the proposals below, this section describes the code.

**Reviews.** Intervals are a setting (default 1, 3, 7, 14, 30, 60 days). Only the first retrieval of a
skill on a date moves the ladder. A failure goes back to the start and counts a lapse (each lapse shortens
intervals by 15 %); a failure rated confident is reviewed first as a possible misconception; an unaided
pass moves up (x0.85 at level 1, x1.15 at level 3); an unaided pass rated unsure stays; a pass with help
moves down. An exam date caps the interval at a third of the time left. The 7-day retention gate does not
change with the setting.

**Confidence** (optional, 1 to 5) is compared with the first graded result of each attempt. It affects
review order and timing only. It awards no mark, evidence or mastery.

**Planner.** Resume an open exercise; then overdue and due reviews, critical mistakes, open mistakes, weak
skills, skills passed only with help, transfer, new skills in prerequisite order, maintenance. Reviews
are held to the configured share of a session (at least half when there is a backlog) and, from 45
minutes, room is kept for something new. Overdue reviews that do not fit are listed, never dropped. Left
over minutes are filled with recall questions. Times are the learner's median per family and level once
known. A scenario is chosen by what was met longest ago.

**Recall** is 24 questions (command, prediction, troubleshooting, concept), taken in turn by kind,
self-rated. It changes no skill state.

**Learning loop** (optional): predict before, observe with the picture, answer six reflection prompts,
keep notes, then take the suggested problem that uses the same skills differently.

**Help.** Opening the picture of the machine is help: that attempt is "some help" and not independent.
Exam conditions have no hints, pictures, prompts or notes.

**Mistakes** move open → practising → corrected → independently verified (unaided, another exercise) →
resolved (verified again on a later date, or at once for a critical one); a return is "recurring".

## Built in 1C

- Three modes: **guided** (concept and worked example first), **independent** (problem first, help only on
  request) and **free practice** (no objectives). Guided attempts are never recorded as unaided.
- Five hint levels, opened in order; the complete solution needs confirmation. Assistance is summarised as
  no help, some help (hints 1 and 2, the concept, or guided mode), substantial help (3 and 4) or solution
  viewed. After substantial help, take a fresh variation.
- Recall checkpoints: answer first, then see the model answer and a rubric, and rate yourself. The first
  answer stands. No keyword matching, no AI service.
- Two families, three levels each (33 scenario types since 1E; see [coverage](coverage.md)).
- Since 1D, attempts are graded; [grading](grading.md) says how sections 2 to 4 below are applied and
  where they are not yet.

## 1. Methodology mapped to mechanics

| Principle | Where it acts in the software |
|---|---|
| Problem-first, productive struggle | A lesson opens on a graded task; explanation unlocks after a submission or a hint request |
| Prediction and confidence | Required (1 to 4) before the terminal opens |
| Hands-on practice | Only practical evidence counts toward mastery |
| Mental models | Diagram of actual, initial and desired state after submission |
| Retrieval, spacing | Review queue, free response, no notes |
| Worked examples, fading | Full example, then partial, then none; fading stage stored per skill |
| Corrective feedback | Per-requirement results immediately, answer withheld |
| Interleaving | Mixed blocks never place two exercises of one skill family back to back |
| Self-explanation, metacognition | Teach-back rubric and end-of-session calibration |
| Transfer, error-driven | Transfer families and mistake-generated exercises |

Learning preferences (puzzles, concise text) are hypotheses. The application compares delayed retention
after each activity type, and reports a difference only with at least 20 observations per type. With one
learner this is suggestive, never proof.

## 2. Evidence

Each submission produces one evidence row per skill that has a requirement in the task:

`skill, instance, family, context, outcome, hint_level, first_submission, confidence, active_seconds, local_date, valid`

- **context:** `initial` (pretest or first learning), `immediate`, `independent`, `delayed`
  (7 or more days since the last success), plus a `transfer` flag.
- **Independent success:** the skill's mandatory requirements all pass on the **first** submission,
  hint level 0, no worked example of that template viewed in the previous 24 hours, unseen seed.
- A pass after feedback is **corrected**; a pass after hints is **assisted**. Both are kept and shown.
- Checking your work and iterating is allowed, but only the first submission can be independent.
- Infrastructure or grader failure marks the row `valid = false`. It counts for nothing.

## 3. Mastery

### Gates

| # | Gate (default) |
|---|---|
| G1 | At least 5 independent successes |
| G2 | Across at least 3 problem families |
| G3 | On at least 3 different America/Jamaica dates |
| G4 | Accuracy of at least 90% over the last 10 non-`initial` first submissions, minimum 5. Hinted attempts count as not successful |
| G5 | One independent success at least 7 days after the previous success |
| G6 | One independent success on a transfer family |
| G7 | Reboot verification passed, where the skill has persistent state |
| G8 | No open critical misconception |

With fewer than 10 observations, G4 effectively requires all of them to succeed. `initial` attempts are
excluded so that failing a pretest does not count against you.

A **critical misconception** is a listed destructive or dangerous error that a grader detects, such as
formatting a device holding data, or replacing supplementary groups when asked to add one. It clears
after two independent successes on exercises that could trigger it.

### States

Evaluated in this order; the first match wins.

| State | Rule |
|---|---|
| Needs remediation | Critical misconception open, or 2 of the last 3 unhinted retrievals failed |
| Review due | Was Independent or better and the due date has passed |
| Mastered | All gates met |
| Awaiting retention check | G1 to G4, G6, G7 met; G5 not yet |
| Independent | At least 2 independent successes in 2 families |
| Practising | At least 1 successful attempt of any kind |
| Learning | At least 1 attempt |
| Introduced | The problem or lesson has been opened, with no attempt yet |
| Not assessed | No valid evidence |

A prerequisite is met at Independent, Awaiting retention check, Mastered or Review due (approved
2026-12-29, implemented in `apps/core/states.py`). Simulated labs never produce evidence.

The skill page shows every gate as met or unmet, and names the next action.
A single failed review shortens the interval; it does not remove mastery by itself.

### Non-linear learning (1B)

Nothing is locked. Prerequisites only order recommendations (this replaces any "unlock" wording below).
Any skill can be opened and practised in a free lab. Challenging a skill, prerequisite checks and the
diagnostic need grading; skipping ahead awards nothing. Only graded evidence changes a skill's state.

## 4. Review scheduler

Ladder: `same session (at least 20 minutes later), 1, 3, 7, 14, 30, 60` days.

| First retrieval of the day | Step change |
|---|---|
| Independent success, confidence 3 or 4, within 1.5 times expected time | +1 |
| Independent success, but low confidence or slow | 0 |
| Assisted or corrected | -1 (not below 1 day) |
| Failed | back to 1 day |
| Failed with confidence 4 | back to 1 day, and ask a misconception question |

- Only the first retrieval of a skill on a date moves the ladder. Repetition in one sitting is not retention.
- After repeated lapses: `interval = max(1, round(step_days * 0.85 ** lapses))`.
- With an exam date, intervals are capped at `max(1, days_remaining // 3)`.
- Priority when overdue: `days_overdue / interval`, then number of dependent skills.
- Reviews take at most 35% of a session. The rest is spread over following days, not stacked.
- One composite task can satisfy several due skills.

## 5. Diagnostic

1. Start with one composite task at mid depth in each category.
2. Success: mark its ancestors `likely_known` (inferred, never counted as mastery evidence) and probe deeper.
3. Failure: probe direct prerequisites until the gap is located.
4. Vary formats: tasks, recall, output prediction, find-the-error, state reading.
5. Stop a category once each skill is demonstrated, likely known, likely gap, or blocked.

It runs in resumable 25-minute blocks, expected to total about 4 to 6 hours. Solutions stay hidden until
the diagnostic ends. It outputs the knowledge map, gaps, order and a workload range.
`likely_known` skills are confirmed by short bypass tasks before dependents rely on them for long.

## 6. Daily session planner

Deterministic for a given history, date and settings, and every item records why it was chosen.

```text
plan(minutes, today):
  blocks = split into 25-minute focus blocks with 5-minute breaks
  budget = { recall 17%, weakness 25%, new 33%, mixed 17%, reflection 8% }
  if overdue_minutes > 2 * recall:  move half of "new" to recall
  if last 5 new-skill attempts < 40% success:  move 10% from new to weakness, lower difficulty
  recall   <- due reviews by priority
  weakness <- recurring mistakes, then Needs remediation, then weak prerequisites of the next new skill
  new      <- skill with met prerequisites and the most dependants, preferring a category already open
  mixed    <- Independent-state skills, no two adjacent from one family
  reflect  <- calibration summary and one teach-back prompt
  fit items using each template's measured median duration
```

15-minute sessions are recall only. Missed days create no debt: the next plan is rebuilt from current
state. For 24 hours a week, suggest 6 days of two 120-minute sessions, with one day off.

**Adapting within a session:** two independent successes in a row raise difficulty; two failures of the
same requirement drop to a narrower exercise on the failing skill.

## 7. Hints and remediation

Levels 0 to 5 as specified. Each template supplies its own text for levels 1 to 4. Level 4 or 5 forces a
fresh instance later before independence can be credited.

Failures route to a skill through the requirement that failed, then confirm the cause:

| Observed | Possible causes | Probe before concluding |
|---|---|---|
| LV grown, file system size unchanged | Missing concept, or forgot the flag | "What does `df` measure, and what did `lvextend` change?" |
| Correct mount now, gone after reboot | Missing persistence concept, or bad `fstab` line | Compare `findmnt` with `/etc/fstab` |

The journal stores **observed** (from the grader) and **inferred** (from the probe or your own selection)
separately. Unknown stays unknown.

## 8. Exercise generation

A template declares: parameters and constraints, setup and fault injection, requirements (weight,
mandatory, skill, check), reference solution, at least one alternative solution where one exists, hints,
and a **family**. Changing names or sizes stays within a family. A different reasoning problem
(create, repair, diagnose, migrate) is a new family.

Before a template version can be served it must, on real VMs and across sampled and boundary seeds:

1. Fail at least one mandatory check in the untouched state.
2. Pass every check after each reference and alternative solution.
3. Still pass after reboot.
4. Fail for each listed wrong solution.

Each live instance also runs setup verification and the untouched-state check before you see it.

## 9. Metrics

| Metric | Calculation | Shows "insufficient evidence" when |
|---|---|---|
| Curriculum coverage | objectives with any valid evidence / 62 | never |
| Objective mastery | objectives whose skills are all Mastered / 62 | never |
| Independent accuracy | independent successes / unhinted first submissions, last 30 days | fewer than 10 |
| Assisted success | successes among hinted attempts, last 30 days | fewer than 10 |
| Delayed retention | successful `delayed` retrievals / all, last 60 days | fewer than 10 |
| Independence trend | share of successes with hint 0, by week | fewer than 4 weeks |
| Calibration | mean confidence bucket accuracy gap | fewer than 30 |
| Study hours | active time, idle over 5 minutes excluded | never |
| Readiness | minimum of (mean of last 2 full mock scores, share of objectives with delayed success) | fewer than 2 mocks, or under 80% assessed |

Readiness is labelled an internal practice estimate and is deliberately conservative.

## 10. Recommendations that would materially improve learning

1. **Build the lab first.** Without it the app can only test recall, which is not what EX200 tests.
2. **Do not let building the app replace studying.** Practise by hand in a plain VM from week one.
3. **Practise finding answers offline.** Make `man -k`, `info` and `/usr/share/doc` an assessed habit;
   exam mode allows nothing else.
4. **Drill confusable pairs:** `usermod -G` and `-aG`, `chcon` and `semanage fcontext`, runtime and
   permanent firewall rules, `>` and `>>`, hard and soft links.
5. **Require a verification step** ("how do you know it worked?") and a reboot before declaring done.
6. **Keep puzzles as warm-ups.** They are tracked separately and never satisfy a mastery gate.
7. **Spread the 24 hours.** Spacing and sleep matter more than marathon days.
8. **Set an exam date after the diagnostic,** then adjust it from mock results.
