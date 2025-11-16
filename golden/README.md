Feature Flag Service (FFaaS) — Golden/Oracle Dataset

Purpose
- Oracle reference implementation for the base FFaaS functionality to validate behavior.

Run
- BASE tests: ./run_tests.sh
- With docker compose: TASK_ID=BASE docker compose up --build

Environment
- FLAG_DB_PATH (default flags.sqlite)

APIs (base)
- GET /health
- Admin:
  - POST /v1/environments
  - GET /v1/environments
  - POST /v1/flags
  - GET /v1/flags?environment={key}
  - GET /v1/flags/{environment}/{flag_key}
- Evaluation:
  - POST /v1/evaluate

This golden dataset mirrors stubbed base for oracle verification; advanced features are added via tasks.

