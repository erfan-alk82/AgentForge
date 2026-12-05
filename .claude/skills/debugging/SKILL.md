---
name: debugging
description: Diagnose bugs systematically using logs, reproduction steps and minimal fixes.
---

# Debugging

- Reproduce the issue before changing code when possible.
- Identify expected behavior, actual behavior and the smallest failing case.
- Inspect relevant logs and call paths.
- Separate root causes from symptoms.
- Avoid speculative changes across unrelated modules.
- Add a regression test when a bug is fixed.
- Do not hide errors with broad exception handling.
- State what remains unverified.
