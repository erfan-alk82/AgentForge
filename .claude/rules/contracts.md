---
paths:
  - "backend/agentforge/api/**"
  - "backend/agentforge/models.py"
  - "backend/agentforge/config.py"
  - "frontend/src/api/**"
  - "frontend/src/lib/timeline.ts"
---

# Contract Rules

- Renames keep the old name working: an environment variable, API path, stored value or command
  that people may use gets an alias, a test, and a note in the changelog on when it goes away.
- Readers are lenient: an unknown event type or a missing optional field is skipped, never a
  crash. Runs recorded by older versions must still open.
- A new run event needs its producer, `buildTimeline` in `frontend/src/lib/timeline.ts`, a row in
  `Timeline.tsx` and a test.
- Secrets never leave the server. Responses, events and logs say only that a key exists
  (`has_api_key`), and listing things never needs to decrypt one.
- A request that a client or service may send twice must not do the work twice.
- Backend schemas and `frontend/src/api` types change in the same pull request.
