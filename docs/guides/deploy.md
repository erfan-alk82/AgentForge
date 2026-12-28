# Deploy after a merge, and roll back

Off until a project owner sets a deploy command or a webhook, under the project's settings.

> Commands run on the AgentForge server, as its user, with no sandbox (ADR 0039). Use them only
> for a project whose owners you would let type on that machine.

## What happens

1. A pull request that AgentForge published is merged, by you or by the
   [merge policy](../decisions/0046-merge-policy.md). AgentForge keeps watching it for up to a day.
2. A deployment appears as **pending**. It runs when an owner approves it, or at once if the owner
   turned on **Deploy after a merge without asking**.
3. The command runs in the task's workspace folder; then the webhook is called, if set.

AgentForge does not update that folder. Have the command fetch what it needs:

```powershell
git fetch origin; ./deploy.ps1 $env:AGENTFORGE_DEPLOY_SHA
```

`AGENTFORGE_DEPLOY_SHA` is the commit to deploy and `AGENTFORGE_PREVIOUS_SHA` the one before it.
The webhook gets `{"action", "repo", "sha", "previous_sha"}` as JSON and must answer 2xx. Its
address is stored encrypted and never shown again.

## Rolling back

**Roll back last deploy** records a rollback to the commit deployed before the last one, shows
the command, and runs it when you confirm. `previous_sha` is empty after the first deploy.

## Records

Every deployment keeps its command, commit, who approved it, the result and the end of its
output with credentials masked. Starting and finishing are written to the audit log. One
deployment runs at a time per project; one interrupted by a restart is marked failed and is not
repeated.
