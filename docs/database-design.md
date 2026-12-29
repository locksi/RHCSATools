# Database design

## Implemented (Milestone 1A migrations)

| App | Tables | Key constraints |
|---|---|---|
| `accounts` | `LearnerProfile`, `StudyAvailability`, `Qualification` | one row per weekday; weekday 0 to 6 |
| `curriculum` | `CurriculumVersion`, `Category`, `ExaminationObjective`, `Skill`, `SkillPrerequisite` | one active version; unique codes per version; no self-prerequisite |
| `labs` | `LabEnvironment`, `VirtualMachine`, `LabSnapshot`, `HostReadinessReport` | one live lab per owner; unique machine and snapshot names |

`LabEnvironment.environment_type` records `simulated` or `libvirt`, so later evidence can always be traced
to the kind of machine it came from. Exercise, attempt, evidence and mastery tables are **not** created
yet; they arrive with the code that writes them (1C, 1D, 3). `VirtualizationHost` will be added with
remote hosts.

## Added in 1B (`labs.0002`)

| Change | Purpose |
|---|---|
| `LabJob` | Queued operation: id, owner, lab, operation, status, progress, timestamps, timeout, attempts, error, worker, heartbeat. One active job per lab (partial unique constraint) |
| `LabPolicy` | Single row: resource profile and preferred image |
| `LabEnvironment`: `host`, `image_id`, `distro`, `distro_version`, `emulated`, `login_password`, `last_activity_at` | What a lab really runs on, and where |
| `VirtualMachine.address` | Address on the lab network |

Additive: existing 1A rows keep defaults. No curriculum or learner data changes.

## Added in 1C (`labs.0003`, `exercises.0001`, `terminal.0001`)

| Table | Holds | Key constraints |
|---|---|---|
| `LabEnvironment.setup` | The exercise starting state, reapplied on reset | |
| `exercises.Attempt` | Learner, family, level, scenario, seed, mode, status, title and requirements snapshot, skills, objective codes, lab (nullable), environment, distribution, setup state, resets, hint level, solution viewed, prediction, active seconds, start and end | one open attempt per user |
| `exercises.HintUse` | Which help was opened, when (level 0 is the concept) | unique per attempt and level |
| `exercises.Reflection` | Recall answer and self rating | one per attempt and question |
| `exercises.StudyInterval`, `StudyClock` | Active study intervals; the credit watermark that prevents double counting | one clock per user |
| `terminal.TerminalTicket` | Hashed single-use ticket | unique hash |
| `terminal.TerminalSession` | Open and closed connections and why they closed; no content | |

Attempt states: started, in progress, abandoned, submitted for grading (unused until 1D), completed
without verification, infrastructure failure. There is no passed or failed state yet.

# Full design (proposed)

## Curriculum and content

```mermaid
erDiagram
  CurriculumVersion ||--o{ ExaminationObjective : contains
  CurriculumVersion ||--o{ Skill : contains
  ExaminationObjective }o--o{ Skill : "assessed by"
  Skill ||--o{ SkillPrerequisite : requires
  Skill ||--o{ Lesson : has
  Lesson ||--o{ WorkedExample : has
  ExerciseTemplate ||--o{ ExerciseRequirement : defines
  Skill ||--o{ ExerciseRequirement : "evidenced by"
  ExerciseTemplate ||--o{ Hint : offers
  ExerciseTemplate ||--o{ ExerciseInstance : "generates with seed"
```

## Practice, grading and mastery

```mermaid
erDiagram
  LearnerProfile ||--o{ Qualification : holds
  LearnerProfile ||--o{ StudyPlan : has
  StudyPlan ||--o{ StudySession : schedules
  StudySession ||--o{ SessionActivity : orders
  ExerciseInstance ||--o{ ExerciseAttempt : "attempted as"
  SessionActivity ||--o| ExerciseAttempt : produces
  ExerciseAttempt ||--o{ Submission : records
  Submission ||--o{ GradingResult : "per requirement"
  ExerciseAttempt ||--o{ HintUsage : records
  Hint ||--o{ HintUsage : revealed
  Submission ||--o{ Evidence : yields
  Skill ||--o{ Evidence : about
  Skill ||--o{ SkillMastery : "state per learner"
  MasteryPolicy ||--o{ SkillMastery : computes
  Skill ||--o| ReviewSchedule : "next due"
  ReviewSchedule ||--o{ ReviewHistory : logs
  Evidence ||--o{ Mistake : raises
  Mistake ||--o{ Mistake : "recurrence of"
  LearnerProfile ||--o{ LearningRecommendation : receives
```

## Labs and examinations

```mermaid
erDiagram
  LabEnvironment ||--|{ VirtualMachine : contains
  VirtualMachine ||--o{ LabSnapshot : has
  ExerciseAttempt }o--o| LabEnvironment : "runs in"
  MockExamination ||--o{ PracticalAssessment : "composed of"
  PracticalAssessment }o--|| ExerciseInstance : uses
  MockExamination ||--o{ ExaminationAttempt : "taken as"
  ExaminationAttempt }o--|| LabEnvironment : "runs in"
  ExaminationAttempt ||--o{ Submission : grades
```

## Key fields

| Entity | Notable fields |
|---|---|
| `Skill` | stable slug, evidence flags |
| `ExerciseTemplate` | version, family, transfer flag, certification status |
| `ExerciseInstance` | seed, parameters, frozen requirement snapshot |
| `Submission` | number, facts collected (JSON), grader version, infrastructure status |
| `GradingResult` | requirement, `pass` / `fail` / `not_run`, observed, expected (never sent to the browser in assessments) |
| `Evidence` | as listed in the learning design |
| `SkillMastery` | state, gate results, policy version, computed at |
| `Mistake` | category, observed, inferred cause, inference source |

## Integrity rules

- `Evidence`, `Submission`, `GradingResult` and `ReviewHistory` are append-only. Corrections add a
  superseding row with a reason, for example when a grader bug is found.
- `SkillMastery` and `ReviewSchedule` can be rebuilt from history under a stated policy version.
- Published templates, grading definitions, policies and curriculum versions are immutable.
- Foreign keys into history use `PROTECT`.
- The prerequisite graph is checked for cycles on import.
- At most one active attempt per lab, enforced by a partial unique constraint.
- Timestamps are stored in UTC. Study dates are derived in `America/Jamaica` and stored with the evidence.
