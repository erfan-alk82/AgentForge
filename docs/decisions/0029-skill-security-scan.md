# ADR 0029: Scan skills before they are saved

- **Status:** Accepted (issue #96)
- **Date:** 2026-12-24

## Context

A skill is text an agent will follow, so a bad one is a supply-chain risk. The preview
already showed a few informational warnings, but nothing enforced them.

## Decision

- One pattern scanner (`skill_scan.py`) replaces those warnings. It reads the name,
  description and body.
- **High** findings (skipping or weakening approvals, ignoring other instructions, hiding
  actions from the user, sending key files away, piping a download into a shell, deleting
  the root or home folder, remote or encoded shells, invisible text) need an explicit
  acknowledgement. **Medium** (risky commands, network calls, skip flags) and **low**
  (shell code blocks) only inform.
- The server enforces it on every write: marketplace install, update, create, edit,
  rollback and package install. Without the acknowledgement the request fails with 409
  `skill_needs_confirmation`, and `error.details` holds the digest and the findings.
- The acknowledgement is that digest: SHA-256 of the exact name, description and body, or
  for a package the digest of the whole document. Text that changes afterwards is not
  covered. Nothing is stored, so each later write is scanned and confirmed again.
- There is no level that can never be installed. Patterns also match legitimate text, such
  as a security skill quoting an attack, and the user is the one who decides.

## Limits

- **This is a warning aid, not a security boundary.** A rewording, another language or an
  encoding gets past it. The boundary remains the approval settings, which a skill cannot
  change.
- A sentence that forbids something ("never skip approvals") is shown as medium. A writer
  can abuse that wording.
- Skills installed before this change are not scanned until they are written again.
- A package's agent instructions and workflow jobs are not scanned, only its skills.
