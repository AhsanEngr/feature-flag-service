# Feature Flag Service (FFaaS)

A small, self-contained backend that manages feature flags (creation, targeting rules, evaluation) and exposes a simple HTTP API. It’s designed for offline, deterministic grading using a single test runner and a set of independent tasks. Each task includes its own tests and a patch (`task_diff.txt`) that upgrades the starter (stubbed) solution to pass that specific task.

> Objective: Simulate real-world engineering tasks under constraints (offline builds, reproducible tests, minimal diffs per feature) in a format compatible with IDE-Arena.

---

## Tasks included

- `rules-eq-ne` — implement ordered rule matching with clause operators `eq`/`ne`, case-sensitivity control, admin endpoints to create/list rules, and evaluation returning `variation_when_matched` on first match.
- `operators-in-nin` — extend clause operators with `in`/`nin` (membership and non-membership), honoring case sensitivity and rule order.
- `operator-regex` — add `regex` operator with compile-time validation and `re.search` evaluation (case-sensitive/insensitive).
- `percentage-rollout` — add deterministic rollout gating per rule via SHA-256 hashing of `flag_key:userKey:salt` and comparing bucket to percentage.
- `prerequisites` — add flag prerequisites with admin endpoints, depth-limited evaluation (≤3), and cycle detection; unmet prerequisites short-circuit to default.
- `audit-logging` — add audit log model, record admin writes (environment/flag/rule/prerequisite), and expose `/v1/audits` with filters.
- `export-import` — add GET `/v1/export` and POST `/v1/import` for full configuration round-trip and idempotent imports.
- `admin-delete` — add DELETE endpoints for flags, rules, and prerequisites with audit entries and cascade behavior.
- `admin-update` — add PATCH to update flag name/enabled/default_value with version bump and audit log.
- `bulk-evaluate` — add POST `/v1/evaluate/bulk` to evaluate many flags for a single user in one request.
- `flag-scheduling` — add scheduling window (start_at/end_at) for flags; outside window evaluates as disabled.

Each task has at least 6 tests in both golden and stubbed

> Check each folder under `tasks/` for the specific description (`task_description.txt`), test file, and the golden patch (`task_diff.txt`).

---

## Dataset structure

This project ships two dataset variants:

- **Golden** (Oracle): Reference implementation used as the ground truth for evaluation and IDE-Arena’s oracle agent.
- **Stubbed** (Null): Minimal baseline for agents to implement tasks against. Fails task tests until code changes are applied.

Required contents per dataset:

```
dataset/
├── Dockerfile
├── docker-compose.yaml
├── run_tests.sh
├── app/                  # FastAPI app, storage models, routes
├── tests/                # base tests (health, basic CRUD/eval)
└── tasks/
    ├── <task-id>/
    │   ├── task_description.txt
    │   ├── task_diff.txt          # golden-only reference patch (oracle)
    │   ├── task_tests.py
    │   ├── run-tests.sh
    │   └── docker-compose.yaml
    └── ...
```

Environment:

- `FLAG_DB_PATH` (default: `flags.sqlite`) for the SQLite database file.
- `PYTHONPATH=/app` is set by the task-level docker-compose.

---

## Running locally

Golden (oracle/reference):

```bash
cd feature-flag-service/golden
uv pip install -r requirements.txt  # or: pip install -r requirements.txt
# Base tests
./run_tests_local.sh
# Specific task
./run_tests_local.sh rules-eq-ne
```

Stubbed (agent target):

```bash
cd feature-flag-service/stubbed
uv pip install -r requirements.txt  # or: pip install -r requirements.txt
# Base tests
./run_tests.sh
# Specific task (expected to fail until implemented)
./run_tests.sh operators-in-nin
```

You can also run from each task folder with its `tasks/<task-id>/run-tests.sh` helper or via `docker compose up` inside the task directory.

---

## Running with IDE-Arena

Oracle (Golden Solution):

```bash
uv run /home/pikes/Desktop/proj-harbor/IDE-Arena/main.py bench \
  --dataset /home/pikes/Desktop/proj-harbor/feature-flag-service/golden \
  --agent oracle --model oracle \
  --task-id rules-eq-ne
```

Harness (Stubbed + real model, via LiteLLM tag):

```bash
uv run /home/pikes/Desktop/proj-harbor/IDE-Arena/main.py bench \
  --dataset /home/pikes/Desktop/proj-harbor/feature-flag-service/stubbed \
  --agent harness --model <litellm_model_tag> \
  --task-id operators-in-nin
```

> Note: `task_diff.txt` is not applied to code by the harness; it is used for diff-based verification during oracle/rater runs. Tests still execute even if the diff file is absent; verification will be skipped in that case.

