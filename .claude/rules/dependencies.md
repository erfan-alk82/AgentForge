---
paths:
  - "backend/pyproject.toml"
  - "backend/uv.lock"
  - "frontend/package.json"
  - "frontend/package-lock.json"
  - "rust/**/Cargo.toml"
  - "**/Dockerfile"
  - ".github/workflows/**"
---

# Dependency Rules

- Explain the value of a new dependency in the pull request; prefer the standard library.
- Do not add a version that was published less than three days ago, so that a hijacked release has
  time to be noticed. A security fix does not wait; name the advisory in the pull request.
- Install from the lockfile (`uv sync --locked`, `npm ci`) and commit lockfile changes together
  with the manifest. Never pipe a download into a shell.
- Pin a new third-party GitHub Action to a full commit SHA, with the version in a comment.
- Give workflows the least `permissions` they need, and never print secrets.
