# ADR 0024: Model tiers

- **Status:** Accepted (issue #81)
- **Date:** 2026-12-22

## Decision

- A tier says how much model a job needs: `local`, `economy`, `mid` or `strong`. `default`
  means the agent's own model, as before.
- Agents, tracked tasks and the product owner name a tier and never a model. Each project maps
  tiers to providers in its settings (owner only), so changing the model behind a tier changes
  no agent, spec or workflow.
- A tier without a mapping, or mapped to a provider that was removed, picks a connected model
  that meets the tier's requirements, through the capability-aware selection of ADR 0013.
- "Local" outranks the mapping: for the `local` tier, and for an agent that requires
  `local_only`, a mapped provider that isn't local is passed over for a local one meeting the
  tier. Without one the task does not start.
- A tier wins over the agent's own provider. A tracked task's tier applies to its executors.
- The run records why each model was chosen and shows it in the timeline.
