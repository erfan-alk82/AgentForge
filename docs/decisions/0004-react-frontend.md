# ADR 0004: React with TypeScript and Vite

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

AgentForge needs a dedicated local dashboard for task management, agent activity, workflow traces, configuration, and approval requests.

## Decision

Use React with TypeScript and Vite.

The frontend is a client-side application that communicates with the Python API over HTTP and a streaming transport such as Server-Sent Events or WebSockets, selected during implementation.

Next.js is not required for the initial local dashboard because server-side rendering and SEO are not primary requirements.

## Consequences

### Positive

- Familiar ecosystem and broad contributor base.
- Fast development server and simple static build.
- Clear separation between UI and backend.
- TypeScript improves API contract safety.

### Negative

- API types must be kept synchronized.
- Authentication and browser security still matter if the API is exposed beyond localhost.

## Revisit when

The project adds hosted multi-user deployment or requirements that justify a server-rendered framework.
