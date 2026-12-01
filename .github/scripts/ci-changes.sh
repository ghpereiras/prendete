#!/usr/bin/env bash
# Tells the CI which sides of the repository a pull request touches, so the jobs of the other side can be
# skipped. Prints two lines for $GITHUB_OUTPUT: `backend=true|false` and `frontend=true|false`.
#
# Run from the checkout GitHub makes for a pull request: a merge of the branch into the base, whose first parent is
# the base, so `HEAD^1..HEAD` is exactly what the pull request changes. Everything that is not understood runs:
# this script may only ever skip work when it is sure.
set -euo pipefail

# What each side runs from. If a test starts reading a file outside these, add it here.
BACKEND_PATHS=(app alembic alembic.ini tests evals scripts requirements.txt ruff.toml pytest.ini)
FRONTEND_PATHS=(frontend .node-version)
# A change to a workflow can change what every job does, so it is tested in full.
WORKFLOW_PATHS=(.github/workflows)

touched() { ! git diff --quiet "$BASE" HEAD -- "$@"; }

backend=true
frontend=true

# Only a pull request is filtered: on `main` everything runs, as a net under the filter and because the deploy
# waits for it.
if [ "${EVENT_NAME:-}" = pull_request ] && BASE=$(git rev-parse --verify --quiet HEAD^1); then
  if ! touched "${WORKFLOW_PATHS[@]}"; then
    backend=false
    frontend=false
    if touched "${BACKEND_PATHS[@]}"; then backend=true; fi
    if touched "${FRONTEND_PATHS[@]}"; then frontend=true; fi
  fi
fi

echo "backend=$backend"
echo "frontend=$frontend"
