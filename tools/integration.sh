#!/usr/bin/env bash
# Run on the Fedora host. Collects results into one archive to send back.
# Uses its own virtualenv and a throwaway PostgreSQL test database.
set -u
cd "$(dirname "$0")/.."
: "${RHCSA_DB_NAME:?Set RHCSA_DB_NAME (and RHCSA_DB_USER etc). See docs/testing-report.md}"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="integration-results/$stamp"
mkdir -p "$out"
failed=0

run() {  # name, command...
    local name=$1; shift
    echo "== $name"
    "$@" >"$out/$name.log" 2>&1
    local code=$?
    echo "$name exit=$code" | tee -a "$out/summary.txt"
    [ "$code" -eq 0 ] || failed=1
}

{ git rev-parse HEAD; git status --porcelain | head -20; uname -r; grep PRETTY_NAME /etc/os-release
  python3 --version; } >"$out/environment.txt" 2>&1
# Readiness "not ready" is a finding to report, not a broken test run.
python3 tools/host_readiness.py --output "$out/readiness.json" >"$out/readiness.txt" 2>&1
echo "readiness exit=$?" >>"$out/summary.txt"

run venv python3 -m venv .venv-integration
run install .venv-integration/bin/pip install --require-hashes -r requirements-dev.txt
run tests .venv-integration/bin/python -m pytest -q -p no:cacheprovider -m "not e2e"

# Strip the database password and secret key should a traceback have printed them.
for secret in "${RHCSA_DB_PASSWORD:-}" "${RHCSA_SECRET_KEY:-}"; do
    # Very short values would blank ordinary text, and are not real secrets.
    [ "${#secret}" -ge 8 ] && SECRET="$secret" python3 - "$out" <<'PY'
import os, pathlib, sys
for path in pathlib.Path(sys.argv[1]).iterdir():
    text = path.read_text(errors="replace")
    path.write_text(text.replace(os.environ["SECRET"], "[removed]"))
PY
done

tar -czf "integration-results/$stamp.tar.gz" -C integration-results "$stamp"
echo "Send back: integration-results/$stamp.tar.gz (read it first: it is plain text)"
exit "$failed"
