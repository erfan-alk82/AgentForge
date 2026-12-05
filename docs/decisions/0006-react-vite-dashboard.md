# ADR 0006: Vite-Based React Dashboard

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

AgentForge is initially a local single-user application. The dashboard needs client-side interactivity but does not require server-side rendering or SEO.

## Decision

Use React, TypeScript, and Vite. Keep the frontend in a separate `frontend/` directory. Communicate with FastAPI through a typed API client and a documented streaming interface.

## Consequences

- Frontend and backend can be developed and tested independently.
- Static frontend assets can eventually be served by the backend or a local web server.
- API contract changes must be coordinated.
- Next.js can be reconsidered if hosted multi-user requirements emerge.
