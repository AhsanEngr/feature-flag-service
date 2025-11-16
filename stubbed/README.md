Feature Flag Service (FFaaS) — Stubbed Dataset

Purpose
- Minimal feature flag backend with admin and evaluation APIs.
- Designed for deterministic, offline testing with the IDE-Arena harness.

Run
- BASE tests: ./run_tests.sh
- With docker compose: TASK_ID=BASE docker compose up --build

Environment
- FLAG_DB_PATH (default flags.sqlite)

APIs (initial)
- GET /health
- Admin:
  - POST /v1/environments
  - GET /v1/environments
  - POST /v1/flags
  - GET /v1/flags?environment={key}
  - GET /v1/flags/{environment}/{flag_key}
- Evaluation:
  - POST /v1/evaluate

This stub covers base functionality only; advanced rules, segments, rollouts, and audits are added via tasks.***

