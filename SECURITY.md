# Security Policy

AgentForge can connect language models to tools, files, browsers, and code execution environments. Treat it as a system that may perform consequential actions. Security controls are a core design requirement, not an optional add-on.

## Supported versions

| Version | Security fixes |
| --- | --- |
| Latest 1.x release | Yes |
| Before 1.0 | No, upgrade to 1.x |

Fixes are made on the default branch and published in the next 1.x release.

## Reporting a vulnerability

Do not publish exploitable vulnerabilities, credentials, private logs, or proof-of-concept payloads in public issues.

Report security concerns privately through the security reporting feature on the GitHub repository, if enabled, or contact the maintainers using the private contact channel listed in the repository profile. Include:

- Affected version or commit.
- Impact and conditions required.
- Reproduction steps, avoiding real secrets or personal data.
- Suggested mitigation, if known.

Allow maintainers reasonable time to investigate and coordinate a fix before public disclosure.

## Security baseline

- Keep the API bound to localhost by default.
- Do not expose unauthenticated administrative endpoints.
- Store secrets in environment variables or an appropriate secret store; never commit them.
- Redact credentials and sensitive prompt content from logs.
- Validate all tool arguments and external input.
- Restrict filesystem tools to an explicit workspace.
- Require approval for destructive actions, shell execution, external publication, and other high-impact operations.
- Run code execution in a restricted environment; do not assume a normal subprocess is a secure sandbox.
- Apply network egress restrictions to tools that do not need network access.
- Use least-privilege credentials for external integrations.
- Treat model output, retrieved webpages, files, and tool results as untrusted input.
- Defend against prompt injection by separating instructions from untrusted content and enforcing permissions outside the model.
- Keep dependencies updated and scan them regularly.

## Important limitations

Human approval is not a substitute for isolation. A model must never be the authority that grants itself permissions. Authorization decisions must be enforced by application code and the execution environment.

Reading shell commands to decide which ones need approval ([ADR 0030](docs/decisions/0030-auto-mode-shell-commands.md)) is a safety net, not a sandbox.

Local-first does not automatically mean secure. A local service exposed to a network can still be attacked.
