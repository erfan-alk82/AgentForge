# ADR 0025: Difficulty-based routing

- **Status:** Accepted (issue #82)
- **Date:** 2026-12-22

## Decision

- The product owner lists the files each planned task changes. Fixed rules turn that into a
  model tier (ADR 0024), so routing is repeatable and every choice has a written reason.
- Cross-module changes (more than one folder, tests aside) and changes of more than three
  files go to `strong`; several files in one folder to `mid`; a single file to `economy` when
  tests for it are listed or exist, else `mid`. Without files the task keeps its agent's model.
- The reason is stored with the task and shown on the board and in the run timeline. An owner
  or member can choose another tier.
- When the tier's model has used up its daily budget, a cheaper tier is used and the reason
  says so; it never moves up. Request-rate limits are applied to every call as before.
- If no connected model meets a routed tier, the task runs on its usual model and says so.
  Work set to `local` never leaves the machine.
