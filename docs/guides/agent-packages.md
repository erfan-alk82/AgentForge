# Agent packages

A package is a shareable set of agents: their instructions, tools, model settings, the
skills they use, optional workflows that connect them, evaluation tests and a changelog.

## Install one

**Agents & workflows → Packages.** Paste an `https://` URL or a GitHub path
(`owner/repo@ref:path/to/file.agentpkg.json`) and press **Review**, or press
**Open a file from this computer**.

The review shows every agent's instructions and tools, the skills' full text and the
signature status. Nothing is installed until you press **Install**, and only the exact
document you reviewed can be installed.

The packaged skills go through the [skill security scan](skills.md#security-scan). Serious
findings need a second confirmation for that exact document. Agent instructions are not
scanned, so read them in the review.

- Installing never changes your approval settings. A package's `permissions` are the
  author's suggestion and are only displayed.
- Updating a package updates the agents it created. If the installed version was signed,
  the update must be signed by the same key.
- Removing a package deletes the agents, skills and workflows it created.

## Run its tests

Packages can include evaluation tests. **Run tests** sends each test prompt, with the
agent's instructions and without tools, to a model you choose and checks the reply for
the expected text. The calls count against that provider's budget.

## Write one

Export agents from the same page, or write the JSON by hand:

```json
{
  "format": "agentforge-package/v1",
  "name": "security-auditor",
  "version": "1.0.0",
  "description": "Reviews code for security problems.",
  "changelog": [{ "version": "1.0.0", "notes": "First release." }],
  "agents": [
    {
      "key": "auditor",
      "name": "Security Auditor",
      "role": "reviewer",
      "instructions": "Look for injection, broken auth and leaked secrets.",
      "tools": ["read_file", "search_files"],
      "params": { "temperature": 0.1 },
      "requirements": { "tool_calling": true },
      "skills": ["owasp"],
      "permissions": { "files": "off", "commands": "off", "github": "off" },
      "evals": [
        { "name": "spots eval()", "prompt": "Review: eval(request.args['q'])", "expect": ["injection"] }
      ]
    }
  ],
  "skills": [{ "key": "owasp", "name": "OWASP basics", "body": "Check the OWASP Top 10." }],
  "workflows": [
    {
      "key": "audit",
      "name": "Security audit",
      "nodes": [{ "id": "review", "agent": "auditor" }],
      "edges": []
    }
  ]
}
```

## Sign and verify

Signatures are standard SSH signatures made by OpenSSH's `ssh-keygen`. In `backend/`:

```sh
python -m agentforge.packages sign manifest.json ~/.ssh/id_ed25519 > auditor.agentpkg.json
python -m agentforge.packages verify auditor.agentpkg.json
```

A valid signature proves which key signed the package, not who owns that key. Publish
your key's fingerprint somewhere people already trust. Verification needs `ssh-keygen`
on the machine running AgentForge (in Docker, add `openssh-client`); without it a signed
package shows as "can't verify".

## Community index

Set `AGENTFORGE_PACKAGES_INDEX_URL` to the `https://` URL of a JSON file to list
packages on the Packages tab:

```json
{ "packages": [{ "name": "security-auditor", "description": "…", "url": "https://…" }] }
```

Any static host works, including a file in a GitHub repository.
