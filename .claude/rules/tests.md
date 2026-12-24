---
paths:
  - "backend/tests/**"
  - "frontend/src/**/*.test.ts"
  - "frontend/src/**/*.test.tsx"
---

# Test Rules

- Never sleep a fixed time to wait for async work. Poll the condition with a deadline
  (`time.monotonic()`), and fail with what was awaited and the last state seen, as `_wait_for`
  in `backend/tests/test_runs_api.py` does. In the frontend use `findBy…` or `waitFor`.
- A fixed wait is only for proving that something does *not* happen; say so in a comment.
- Never touch the user's real data: use the `settings` and `client` fixtures of
  `backend/tests/conftest.py`, or a `data_dir` under `tmp_path`.
- No real model, network or paid API. Script the provider's replies.
- Tests run on Windows, Linux and PostgreSQL in CI: no hard-coded path separators, shells or
  SQLite-only SQL.
- When a rule must hold for every member of a set (all tables, all storage methods, all secret
  fields), test the set, so that a new member fails until someone decides about it.
  Examples: `test_storage_contract.py`, `test_migrate_data.py`.
