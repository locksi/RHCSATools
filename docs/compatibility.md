# RHEL 10 and AlmaLinux 10

RHEL 10 is the examination target. AlmaLinux 10 is for development and practice until RHEL media is
available. **Nothing here has been verified against a running RHEL or AlmaLinux system yet**; the
entries are expectations to check, and only RHEL results count as RHEL validation.

| Area | RHEL 10 | AlmaLinux 10 | Effect on practice and grading | Verified |
|---|---|---|---|---|
| Software repositories | Red Hat CDN after registration (`subscription-manager`), or local media | Public AlmaLinux mirrors, or local media | Registration and CDN tasks cannot be practised on AlmaLinux | No |
| Flatpak remotes | Red Hat's remote needs a Red Hat account | No Red Hat remote | Remote setup differs; commands are the same | No |
| CPU baseline | x86-64-v3 | x86-64-v3, plus a separate v2 build | None when the default build is used | No |
| Identity | `ID="rhel"` in `/etc/os-release` | `ID="almalinux"` | Graders must not depend on branding | No |
| Vendor tools (Insights, rhc) | Present or installable | Absent | Outside the exam objectives | No |
| Package versions and defaults | Reference | Rebuild of the same sources, timing and patches can differ | Re-run task certification on RHEL | No |
| Cloud image layout | Single XFS root partition, not the installer's LVM root | Similar | Unlike a DVD install; LVM tasks use the extra disks | No |

Every lab shows its distribution and version. Images are labelled `target` or `compatible-development`
from what was stated at registration: labd does not inspect the image to confirm it.
