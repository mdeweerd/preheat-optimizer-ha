#!/usr/bin/env bash
# Local mirror of the CI pipeline (lint + test jobs).
#
# Usage: bash build.sh [--py-only]
#
# --py-only runs the python-only stages (harness, unit tests) and
# skips the optional host lint tools; the full run adds ruff and
# pre-commit when they are installed locally. The GitLab pipeline
# runs the same checks in .ci/lint.yml and .ci/test.yml; the GitHub
# mirror workflows run them in .github/workflows/.
set -euo pipefail

cd "$(dirname "$0")"
exec bash scripts/run-tests.sh "$@"
