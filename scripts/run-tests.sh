#!/usr/bin/env bash
# Staged local test launcher: the mirror of the CI test job.
#
# Usage: bash scripts/run-tests.sh [--py-only]
#
# Stages:
#   1/3 structural harness selftest (the checker is tested first)
#   2/3 structural checks (manifest coverage, required files, JSON,
#       Python compilation)
#   3/3 unit tests (stdlib unittest)
#
# Unless --py-only (or PY_ONLY=1), stage 4/4 runs the optional host
# lint tools (ruff, pre-commit) when they are installed; a missing
# tool prints its installation procedure and is skipped, since the
# CI lint job owns the authoritative run.
#
# TIMEOUT_S (default 300) bounds the unit-test stage.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
TIMEOUT_S=${TIMEOUT_S:-300}
PY_ONLY=${PY_ONLY:-0}
if [ "${1:-}" = "--py-only" ] || [ "${1:-}" = "--py-only" ]; then
  PY_ONLY=1
fi

log() { printf '[run-tests] %s\n' "$*"; }
die() { printf '[run-tests] ERROR: %s\n' "$*" >&2; exit 1; }

[ -f "$REPO_ROOT/tools/building_sim_check/harness.py" ] \
  || die "harness.py missing; run from the repository root"

log "stage 1/3: structural harness selftest"
python3 "$REPO_ROOT/tools/building_sim_check/harness.py" --selftest \
  || die "harness selftest failed"

log "stage 2/3: structural checks (manifest, required files)"
python3 "$REPO_ROOT/tools/building_sim_check/harness.py" \
  --root "$REPO_ROOT" || die "structural checks failed"

log "stage 3/3: unit tests"
cd "$REPO_ROOT"
if command -v timeout >/dev/null 2>&1; then
  timeout "$TIMEOUT_S" python3 -m unittest discover -s tests -v \
    || die "unittest run failed"
else
  python3 -m unittest discover -s tests -v || die "unittest run failed"
fi

if [ "$PY_ONLY" = "1" ]; then
  log "done (--py-only: host lint tools skipped)"
  exit 0
fi

log "stage 4/4: host lint tools (optional, CI lint job is authoritative)"
if command -v ruff >/dev/null 2>&1; then
  (cd "$REPO_ROOT" && ruff check .) || die "ruff check failed"
else
  log "ruff not installed: skipped (CI lint job runs it;"
  log "  install: pipx install ruff==0.17.7)"
fi
if command -v pre-commit >/dev/null 2>&1; then
  (cd "$REPO_ROOT" && pre-commit run --all-files) \
    || die "pre-commit run failed"
else
  log "pre-commit not installed: skipped (CI lint job runs it;"
  log "  install: pipx install pre-commit==4.7.0)"
fi

log "done (all stages green)"
