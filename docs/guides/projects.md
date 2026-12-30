# Projects and roles

Projects matter in [users mode](authentication.md). Each has its own tasks, chats, workflows,
workspaces, memory and default permissions.

| Role | May |
| --- | --- |
| viewer | read the project |
| member | also run tasks, decide approvals, chat, edit memory and workflows |
| owner | also change default permissions, members, and rename or remove workspaces |
| administrator | everything, in every project, plus providers, agents, skills, MCP servers, packages, integrations, new projects and server folders |

1. An administrator creates a project in **Settings → Projects** and adds its workspace
   (a folder no other project uses).
2. An owner adds people by user name and picks their role.
3. Each person chooses the project to work in under **Settings → Projects**.

Who did what is at `GET /api/v1/audit` (owners see their project, administrators everything).

## Tasks in parallel

In a git repository each task works in its own copy (a git worktree) on its own branch, so tasks
running together don't see each other's changes. **The work is on that branch, not in your
folder, until you merge it.** The branch name is on the task board.

A task waits while a running one may change the same files, as named in the plan. If the plan
names none, it waits for all of them.

The copy is removed when the next task starts after you merged the branch, or with **Remove
copy**. Work that exists only there is deleted only after the owner confirms it. A copy holds
only committed files: no `.env` or `node_modules` from your folder
([ADR 0042](../decisions/0042-task-worktrees.md)).

## Pull requests

With GitHub connected, a done task on the task board (**Specs → Tasks**) has a **Pull request** button. It shows
the repository, the branches and the whole description before anything is sent; confirming it
opens the pull request with your own GitHub token (members and owners).

AgentForge writes the description from what it recorded: the spec's acceptance criteria, each
check's result, the review verdict and the cost. It may be public, so read it: known secrets,
addresses and local paths are replaced, but no filter catches everything.

An owner chooses **One per task** (the default) or **One per spec** under
**Settings → Project → Pull requests**. With one per spec, publish again as more tasks finish
to update the same pull request ([ADR 0037](../decisions/0037-pull-request-with-evidence.md)).

### Failing checks

Under the same settings an owner can turn on **Fix failing checks** (off by default) and choose
how many attempts a failure gets. AgentForge then watches the checks of pull requests it
publishes from that moment, shows their state on the task, and on a failure starts a run that
gets the failing output. That run asks for the usual approvals, including before it pushes.
AgentForge stops and leaves it to you when the attempts are used up, someone else pushes, or the
workspace has changes of its own. It never merges
([ADR 0043](../decisions/0043-ci-fix-loop.md)).
