#!/usr/bin/env bash
# The real-host test run, against the installed labd service. One command:
#     sudo ./tools/virtualization_test.sh
# It creates and destroys virtual machines under its own "virttest-..." name only.
# End any lab you have running first, so the resource limits have room.
set -u
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo" >&2; exit 1; }
cd "$(dirname "$0")/.."
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="integration-results/virt-$stamp"
venv=/var/tmp/rhcsa-virt-venv
socket=${RHCSA_LABD_SOCKET:-/run/rhcsa-labd/labd.sock}
token=${RHCSA_LABD_TOKEN_FILE:-/etc/rhcsa/labd.token}
mkdir -p "$out"

run() {  # name, command...
    local name=$1; shift
    echo "== $name"
    "$@" >"$out/$name.log" 2>&1
    local code=$?
    echo "$name exit=$code" | tee -a "$out/summary.txt"
    return "$code"
}

{ git -c safe.directory="$PWD" rev-parse HEAD; uname -r; grep PRETTY_NAME /etc/os-release
  virsh --version; qemu-img --version | head -1; /usr/bin/python3 --version; getenforce; } >"$out/environment.txt" 2>&1
python3 tools/host_readiness.py --output "$out/readiness.json" >"$out/readiness.txt" 2>&1
run labd-check labd-admin check
run venv python3 -m venv "$venv"
run install "$venv/bin/pip" install --require-hashes -r requirements-dev.txt
failed=0
echo "The tests boot several machines; expect 5 to 20 minutes."
run virtualization env PYTHONDONTWRITEBYTECODE=1 RHCSA_VIRT_TESTS=1 RHCSA_LABD_SOCKET="$socket" \
    RHCSA_LABD_TOKEN_FILE="$token" "$venv/bin/python" -m pytest tests/virtualization -v -s -p no:cacheprovider || failed=1
journalctl -u rhcsa-labd --since "-2 hours" --no-pager 2>/dev/null | tail -200 >"$out/labd-journal.log"
ausearch -m avc -ts recent >"$out/selinux-denials.log" 2>&1

python3 tools/sanitize.py "$out" --secret-file "$token"
tar -czf "$out.tar.gz" -C integration-results "virt-$stamp"
[ -n "${SUDO_USER:-}" ] && chown -R "$SUDO_USER" integration-results
echo "Result: $([ $failed -eq 0 ] && echo PASSED || echo FAILED)"
echo "Send back: $out.tar.gz (read it first: it is plain text)"
exit "$failed"
