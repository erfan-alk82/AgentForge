# ADR 0016: API authentication

- **Status:** Accepted (issue #69)
- **Date:** 2026-12-22

## Context

The API can run host commands and relied only on the loopback bind, the allowed-hosts list and
an origin check. A shared database and a server that other devices reach make authentication
necessary.

## Decision

`AGENTFORGE_AUTH` picks one of three modes. Every request except the health check and the
sign-in itself passes one ASGI middleware, so a new route is protected without doing anything.

- **`local`** (default). A random token is made at each launch and written to
  `<data dir>/auth-token`, readable by the owner. The process that serves the UI (the Vite dev
  server, or nginx in Docker) reads it and adds `Authorization: Bearer` to the requests it
  forwards. The user copies nothing and the browser never holds the token.
- **`users`**. Accounts with scrypt password hashes. Signing in creates a session; the database
  stores only the SHA-256 of its token. The browser gets it as an `HttpOnly`, `SameSite=Strict`
  cookie (which event streams send by themselves); scripts and runners send it as a bearer
  token. Sessions expire, can be rotated, and end when the password changes. Repeated failures
  are throttled.
- **`off`**. No check, and refused unless the API listens on loopback. For tests and tools.

Tokens are compared in constant time and never appear in URLs or logs.

## What local mode does and does not protect

It stops anything that reaches the API port without being able to read the token file: other
accounts on the machine calling port 8000, and other containers. It does **not** separate the
people who can open the UI's port, because the UI server signs their requests. On a machine or
network that other people use, run `users` mode.

In Docker the token is kept in a volume shared by the two containers and survives a restart,
because nginx reads it once at start. `agentforge` does not rotate it by itself there: remove
the `agentforge-auth` volume to get a new one.

## Alternatives considered

- **A token in a sign-in URL** (as notebook servers do): puts a credential in URLs, history and
  logs, which the issue rules out.
- **Handing the browser a token from an open endpoint:** any local process could ask for it too.
- **A third-party identity provider:** needs a network service; can be added later in `users`
  mode without changing the middleware.
