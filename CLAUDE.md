# AgentForge — Project Instructions

## Project Goal

Build AgentForge, an open-source, local-first multi-agent AI platform.
The system coordinates specialized agents for software development,
research, code review, and automation.

## Architecture

- Frontend: React + TypeScript + Vite.
- Backend: Python + FastAPI.
- Orchestration: modular Python components; use LangGraph only where it
  provides clear value.
- Performance layer: Rust + PyO3, optional for the base installation.
- Model providers: provider-neutral adapters; support local and remote models.
- Local inference: Ollama-compatible providers.
- Storage: SQLite initially; keep storage interfaces replaceable.
- Deployment: local-first; Docker is optional during development.

## Engineering Principles

1. Prefer simple, modular, testable implementations.
2. Do not introduce a dependency without explaining its value.
3. Keep Python as the primary orchestration layer.
4. Use Rust only for measured CPU-bound bottlenecks.
5. Keep the base installation usable without Rust or Docker.
6. Never assume a paid subscription includes API access.
7. Free providers must support quotas, rate limits, retries and fallbacks.
8. Do not hardcode API keys, tokens, passwords or private endpoints.
9. Never execute arbitrary agent-generated commands without safeguards.
10. Preserve backward compatibility unless a breaking change is approved.

## Token Efficiency

- Read only files relevant to the current task.
- Inspect project structure before exploring large directories.
- Prefer targeted searches over reading entire files.
- Do not repeat information already present in this file.
- Avoid unnecessary explanations and duplicated code.
- Summarize findings before expanding into implementation.
- Use concise diffs and avoid rewriting unrelated files.
- Do not load every skill or document unless needed.
- Ask before broad refactors or destructive changes.

## Workflow

For non-trivial tasks:

1. Inspect relevant code and existing conventions.
2. State a short implementation plan.
3. Identify risks and affected modules.
4. Implement the smallest complete change.
5. Add or update tests.
6. Run relevant checks.
7. Summarize changed files and verification results.

## Quality Gates

- Python: type hints, clear interfaces, formatting and tests.
- Rust: safe error handling, minimal unsafe code, tests and benchmarks
  when performance is the reason for using Rust.
- React: typed components, accessible UI and predictable state.
- APIs: validation, clear errors and stable schemas.
- Security: least privilege, explicit approvals and restricted filesystem access.

## Agent Behavior

- Do not claim tests passed unless they were actually run.
- Do not invent files, APIs, dependencies or benchmark results.
- If a requirement is ambiguous and materially affects architecture,
  ask one focused question.
- Prefer editing existing modules over creating duplicate implementations.
- Keep documentation synchronized with behavior.

## Frontend Design Quality Standard

For every frontend task:

1. Use frontend-design-direction before designing new pages.
2. Use design-system to maintain consistent design tokens.
3. Use frontend-patterns for React architecture.
4. Use frontend-a11y for accessible interactions.
5. Use make-interfaces-feel-better for visual polish.
6. Use motion-foundations before motion-patterns.

### Visual Quality

- No generic AI-generated dashboard layouts.
- No arbitrary color palettes or inconsistent spacing.
- No unnecessary gradients, glass effects or nested cards.
- Use intentional typography and strong visual hierarchy.
- Every page must have a clear visual identity.
- Use consistent icons and meaningful empty states.

### UX Quality

- Responsive on mobile, tablet and desktop.
- Proper loading, error, success and empty states.
- Keyboard navigation must work.
- Forms must provide clear validation feedback.
- Buttons must provide immediate interaction feedback.
- Navigation must be predictable.

### Motion

- Animations must serve a UX purpose.
- Respect prefers-reduced-motion.
- Avoid excessive animation and layout shifts.

### Final Review

Before completing frontend work:

- Inspect the rendered interface.
- Test mobile and desktop layouts.
- Check typography, spacing and contrast.
- Test all interactive components.
- Fix visible inconsistencies.
- Do not claim visual verification without actually inspecting the rendered UI.
