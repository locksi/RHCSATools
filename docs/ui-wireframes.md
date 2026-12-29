# UI wireframes (proposed)

Numbers below are layout placeholders, not data. Real screens show "insufficient evidence" until earned.

## Shell and dashboard

```text
+-------------+--------------------------------------------------------------+
| Dashboard   |  [ START TODAY'S SESSION ]   [ Continue lab: lvm-extend ]    |
| Today       |--------------------------------------------------------------|
| Learning    |  TODAY: 4 reviews due, then fs.grow (new)     Exam: not set  |
| Practice Lab|--------------------------------------------------------------|
| Explorer    |  Coverage n/62 | Mastered n/62 | Independent --% | Retain --%|
| Challenges  |--------------------------------------------------------------|
| Reviews     |  FORGETTING              REPEATED MISTAKES                   |
| Mistakes    |  links.create  3d late   fstab persistence  x3               |
| Mock Exams  |--------------------------------------------------------------|
| Analytics   |  WEEK ####------ x/24 h  READINESS: insufficient evidence    |
| Settings    |  [ knowledge map ]       [ recent activity ]                 |
+-------------+--------------------------------------------------------------+
```

## Lab workspace

```text
+------------------+-----------------------------------+---------------------+
| SCENARIO      [<]| [server:1] [server:2] [console] + | STATE          [>]  |
| Requirements     |                                   |  initial | current  |
|  [ ] R1 ...      |  $ _                              |  (diagram, hidden   |
|  [ ] R2 ...      |                                   |   in assessments)   |
| Constraints      |                                   | Results             |
| Resources        |                                   |  PASS ...           |
| Hints 0/5        |                        [full]     |  FAIL ...           |
+------------------+-----------------------------------+---------------------+
| Check my work | Hint | Retry | Explain | Reset environment | Next          |
+----------------------------------------------------------------------------+
```

Panels resize and collapse, with keyboard shortcuts. Status uses text and icon as well as colour.
On narrow screens the panels become tabs.

## Before an attempt

```text
| Predict: which layers must change?  [ free text ]                          |
| How confident are you?  ( ) 1  ( ) 2  ( ) 3  ( ) 4        [ Open lab ]    |
```

## Today's session

```text
| Block 1/4   18:42 left                                   [ pause ] [ end ] |
| Now: Recall (2 of 4)          Why this: 3 days overdue                     |
| Next: weakness, new, mixed, reflection            Break after this block   |
```

## Knowledge map

```text
| Filter: [category] [state]        Legend: shape and colour per state       |
|   (storage.devices) -> (storage.gpt) -> (lvm.pv) -> (lvm.vg) -> (lvm.lv)   |
| Selected: fs.grow   State: Practising   Gates 2/8   Next: independent try  |
```

## Mistake journal

```text
| fs.grow | LV 3G, file system 2G | inferred: concept (from your answer) | x2 |
| [ Practise my mistakes ]                                                   |
```

## Mock exam

```text
| 02:14:07 | Task 6 of N  [flag]  | 1 2 3 4 5 [6] 7 ...        [ Submit ]    |
| task text                       | console and shell tabs                   |
```

No hints, diagrams or per-task results until submission.

## Visual explorer

```text
| [Storage] [Permissions] [Systemd] [Network] [SELinux] [Boot] [Filesystem]  |
| /dev/vdb -> vdb1 -> PV -> vg_app (free 0.5G) -> lv_data -> xfs -> /srv/data|
| Source: live lab (collected 12:04)  |  compare: initial / current / desired|
```

## Theme

Deep navy or charcoal by default with a light theme, restrained red accent, green for verified success,
amber for pending review, WCAG AA contrast, no streaks or points.
