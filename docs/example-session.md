# Example: growing a file system, from first problem to mastery

Illustrative design walk-through. The output and dates are examples, not recorded results, and the
commands have not yet been run on a lab VM.

Target skill `fs.grow`; also evidences `storage.devices`, `lvm.vg`, `lvm.extend_lv`.

## Tuesday 29 December 2026: first encounter (`initial`)

**Problem.**
> The reporting application on `server` is running out of space. `/srv/data` must provide at least
> 3 GiB of capacity on its existing logical volume. Existing files must be kept. The change must survive
> a reboot.

Setup: XFS on `/dev/vg_app/lv_data` (2 GiB), volume group on a 2.5 GiB partition, empty spare disk
`/dev/vdc`, sentinel files recorded by checksum.

**Predict.** "Which layers must change?" You answer "the logical volume"; confidence 3.

**Attempt.** You run `lvextend -L 3G /dev/vg_app/lv_data`, get an insufficient space error, run
`vgextend vg_app /dev/vdc`, repeat the `lvextend`, and submit.

```text
PASS  Existing data intact
PASS  Volume group has enough capacity
PASS  Logical volume is at least 3 GiB
FAIL  /srv/data provides the required capacity     (file system is still 2 GiB)
PASS  Mount persists after reboot
```

No solution is shown. You request **hint 1:** "Which layer reports the number `df` shows?"
You still are not sure. **Hint 2:** "Look at how XFS learns that its device became larger:
`man -k xfs`."

**Second attempt.** `xfs_growfs /srv/data`. All pass. Recorded as **assisted/corrected**, not independent.

**Probe.** "Why did `df` not change after `lvextend`?" Your answer is compared with a rubric you score.
Journal: observed `file system 2 GiB, LV 3 GiB`; inferred `missing concept` (from your answer).

**Explain and show.**

```text
/dev/vdb1 --PV--+
                +--> vg_app --> lv_data [3 GiB] --> XFS [2 GiB] --> /srv/data
/dev/vdc  --PV--+                        ^ block device grew; file system has not
```

`lvextend` enlarges the block device. The file system records its own size and must be grown
separately: `xfs_growfs <mountpoint>`, or `resize2fs <device>` for ext4, or `lvextend -r` to do both.

**Same session, 40 minutes later (`immediate`, independent).** New seed, different names and sizes,
ext4. You pass first time with no hints. **Success 1** (family: extend-ext4).

State: Practising. Next review: tomorrow.

## Later retrievals

| Date | Task | Family | Result | Ladder |
|---|---|---|---|---|
| Wed 30 Dec | Grow an XFS volume; VG already has space | extend-xfs | Success 2 | next 3 days |
| Sat 2 Jan | Grow a data volume by a number of extents (`-l`) | extend-xfs | Success 3 | next 7 days |
| Sat 2 Jan | Same sitting: "the disk was enlarged but the app still reports full", diagnose | diagnose-full | Success 4 (does not move the ladder) | unchanged |
| Sat 9 Jan | Transfer: unfamiliar host with ext4 and XFS, partial earlier change, only the symptom given | transfer-migrate | Success 5 | next 14 days (23 Jan) |

**Variation and complication** appear along the way: not enough VG space, extents instead of sizes, a
misleading symptom, and an earlier half-finished change.

**Teach it back (9 Jan):** what you did, why, what an omitted step would cause, how you verified it, and
why XFS cannot be shrunk. Self-scored against a rubric; it does not affect the gates.

## Gate check on 9 January

| Gate | Evidence | Met |
|---|---|---|
| G1 five independent successes | 1 to 5 | yes |
| G2 three families | extend-ext4, extend-xfs, diagnose-full, transfer-migrate | yes |
| G3 three dates | 29 Dec, 30 Dec, 2 Jan, 9 Jan | yes |
| G4 accuracy | 5 of 5 non-initial first submissions | yes |
| G5 delayed | 9 Jan is 7 days after 2 Jan | yes |
| G6 transfer | success 5 | yes |
| G7 persistence | reboot checks passed | yes |
| G8 no critical misconception | none raised | yes |

State: **Mastered**. Next review 23 January. On 2 January it was not yet mastered: only four successes,
no 7-day delay and no transfer task. If the 23 January review fails, the interval drops to one day; a
second failure among the last three moves it to Needs remediation.
