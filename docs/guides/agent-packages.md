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

- You can untick agents and workflows you don't want. A workflow brings the agents it needs.
- Pick a model for each agent, or one for all.
- Installing never changes your approval settings. A package's `permissions` are the
  author's suggestion and are only displayed.
- **Updating** first shows what would change per agent and workflow, with added tools marked.
  For anything you edited since the install you choose: keep yours, take the package's, or keep
  both. Nothing you edited is overwritten without that answer. Your model choice is always kept.
- **Go back a version** reinstalls the one before. **Check for update** (for packages installed
  from a URL or GitHub path) downloads it again, only when you press it.
- Updating a package updates the agents it created. If the installed version was signed,
  the update must be signed by the same key.
- Removing a package deletes the agents, skills and workflows it created.

## Run its tests

Packages can include evaluation tests. **Run tests** sends each test prompt, with the
agent's instructions and without tools, to a model you choose and checks the reply for
the expected text. The calls count against that provider's budget.

## Export

Every agent has an **Export** button, and so does the open workflow. To share several at once,
use **Share several at once** on the Packages tab. A workflow takes its graph, jobs, delegation
setting, agents and their skills with it; an agent used twice is written once. A package holds at
most 20 agents, 10 workflows, 40 skills and 2 MB.

The dialog lists what is inside before you download the file or copy it as JSON, and points out
text that looks like a key, a private address or a path on your computer. It is a hint, not a
guarantee: read the file before you publish it.

**Not included:** models and keys, model tiers and fallbacks, approval settings, MCP servers,
memory and the canvas layout. Whoever installs the package sets those up.

From the command line, so that packages can live in git:

```sh
agentforge packages export --workflow "Plan, build, review" --name my-team > my-team.agentpkg.json
```

Keys come from names and lists are sorted, so a small change gives a small diff.

## Tests and copies

Each agent has **Tests** (prompts and what the reply must and must not contain) that you can
edit and run; exporting the agent includes them. **Duplicate** copies an agent or a workflow as
a starting point.

## Write one

Export agents as above, or write the JSON by hand:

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

## What a package needs

A package can name the MCP servers it expects, and their tools:

```json
"needs": { "mcp_servers": [{ "name": "tickets", "tools": ["search"] }] }
```

The import lists what isn't set up here, including a GitHub connection when an agent uses GitHub
tools. A package never carries a command, argument, address or key, and nothing is installed or
started. In the export, tick the servers to name: only their names and the names of switched-on
tools are written. Packages without `needs` work as before; an older AgentForge refuses a package
that has it.

