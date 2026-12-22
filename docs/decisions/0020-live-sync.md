# ADR 0020: Live sync between devices

- **Status:** Accepted (issue #73)
- **Date:** 2026-12-22

## Context

People sharing a project need to see each other's work appear without reloading, and a device
that was offline must catch up.

## Decision

- Every change to a task, approval, chat, workflow, workspace or memory item appends a row to
  `project_events` with a number that grows by one per project.
- `GET /api/v1/events` streams them (Server-Sent Events). `Last-Event-ID` or `after` resumes
  from a number, so nothing is skipped or reordered. The server reads the database about once a
  second, which also covers changes made by another process. No broker is needed.
- An event holds ids and states only. The client then asks the normal API, which applies the
  normal permissions, so the stream can't leak content.
- The last 5000 events per project are kept. A stream ends after five minutes and the browser
  reconnects, which checks the sign-in again.
- **Transcripts are private by default.** Teammates see a task's state, plan, approvals and
  result; the model's messages and tool output, and other people's chats, only when a project
  owner turns sharing on. This applies to administrators too. Local mode is unaffected.
