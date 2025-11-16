#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH="${PYTHONPATH:-.}:/app"
TASK_ID="${TASK_ID:-percentage-rollout}"
TEST_FILE="tasks/${TASK_ID}/task_tests.py"

if [ -f "/app/requirements.txt" ]; then
  pip install --no-cache-dir -q -r /app/requirements.txt 2>/dev/null || true
fi

cd /app
pytest -q tests/base "${TEST_FILE}"

