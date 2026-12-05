---
name: testing-tdd
description: Create tests, use test-driven development and verify changes across Python, Rust and React.
---

# Testing and TDD

- Write a failing test for new behavior when practical.
- Implement the smallest change that makes it pass.
- Add regression tests for fixed bugs.
- Python: use pytest.
- Rust: use cargo test.
- Frontend: use the test framework already configured in the repository.
- Mock external providers; do not make paid API calls in ordinary tests.
- Test errors, timeouts, invalid input and permission denials.
- Run targeted tests first, then broader checks when appropriate.
- Report exactly which commands ran and whether they passed.
