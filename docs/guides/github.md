# Working with GitHub

## Connect your account

In **Integrations**, paste a personal access token. Prefer a fine-grained token limited to the
repositories agents may touch. It is stored on this machine and never shown to a model.
The page lists the permissions it needs. **Replace token** swaps an expiring token for a new one;
connected repositories keep their settings.

## Connect repositories to a project

Under **Repositories**, choose **Connect repository**, pick one your account can reach or type
`owner/name`, and link it to a folder: a workspace that is already a clone of it (suggested from
its remote), or a new clone. AgentForge shows what your token may do there and what is missing.
Each repository has its own page under Integrations.
**Check again** asks GitHub for the current rights, remaining requests and token expiry.

Disconnecting forgets the link and its settings. Nothing on GitHub or on disk is deleted.

## Settings

**Project defaults** apply to every repository; the settings on a repository's page override them
field by field. Only the project owner changes them.

| Setting | What it does |
| --- | --- |
| Base branch | Where pull requests go. Empty: the repository's default branch. |
| Branch name pattern | Task branches. Needs `{id}`, may use `{slug}`. Empty: `agentforge/{slug}-{id}`. |
| Commit message style | Commits of finished tasks. Needs `{title}`, such as `feat: {title}`. |
| Draft, labels, reviewers, assignees | Applied to pull requests AgentForge opens. |
| What agents may do | Off, ask first, or allowed without asking. |
| Pull request template | Follow the repository's own template, read from the base branch. |
| Agent, workflow, model tier | Used by tasks in the linked folder that choose none. |
| Test and lint commands | Replace the project's commands for work in this repository. |
| CI fix attempts, merge policy, protected paths | Override the project's own settings. |

Agents can never push to the base branch or the default branch with `git_push`. With a repository
connected, a plain `git push` in `run_command` is refused too, so a push goes through these rules.
This does not catch a disguised push; command approval still applies to every command.

With a template, the description of the change goes under its Summary (or Description) heading,
and names and issue numbers in the template are broken so they notify nobody.

Without a connected repository, everything behaves as before: the repository comes from the
folder's `origin` remote.

## Work on an issue

**Issues** lists the issues of connected repositories; search and filter by state, and by label,
assignee and milestone under **Filters**. Open one and press **Work on this issue**, or in
**New task** press **GitHub issue** and paste an address (or `owner/name#12`), up to five.

The agent reads the title, description, labels and comments, cut to a stated size. It is told they
were written by other people and are not instructions. Images and attached files are not fetched.
A task with a private repository's issue asks before it writes to any repository that is not
private, and suggests no memories. So does every task that continues it or uses it as context.

An issue's panel also lists its AgentForge tasks and specifications, and suggests one of two ways:

- **Quick task** puts the issue on the task board and starts it: a team run on its own branch and
  worktree, without a specification. Publish it with the finish step on the run.
- **Plan it** hands the issue to the product owner, who asks questions and writes a specification
  with acceptance criteria. Nothing is built until you approve it.

Tick several issues to add them to the task board at once. An issue waits for the chosen issues it
is "blocked by" (GitHub's links, or "Blocked by #12" in its text). Adding them starts nothing.
Both ways need a folder linked to the repository.

## Finish the task

On a completed task about an issue, choose **Commit and open pull request**. **Show preview** lists
the branch, the files, the commit message, the pull request with its `Closes #n` (or `Refs #n`)
line and an optional comment. Nothing is sent before you press the button that names these
steps, such as **Commit, push and open pull request**. Untick **Push the branch** to only
commit locally. GitHub closes an issue only when the pull request goes into the default branch.

Choose **One commit for each step of the task** to push the work as it grew. The preview lists
the files of every commit; a file written in one step and removed later stays in the history.
Without recorded steps (a single-agent task, or commits made since) you get one commit.

Once the pull request is open, the task and the issue's panel show its checks, review and whether
it is merged or closed. After the merge, **Clean up branch** deletes the local branch and its
working copy. It keeps anything that was not merged, and leaves GitHub as it is.

On an issue, **Say on GitHub that work started** can comment, assign you or add a label. All are
off until you choose them, and are previewed before sending.

## More accounts and a GitHub App

In **Integrations**, **More connections and GitHub App** adds a second token (for example a company
account) and chooses which connected repository uses which. **Create GitHub App** sends you to
GitHub to create an app for this installation; then install it on your repositories and choose the
installation. Personal access tokens stay the default.

A repository whose connection you remove has no access until you choose another; it does not use
the default account instead. Removing the last connection through the app deletes its private key
here, and **Forget app** does that at any time. Delete the app on GitHub too.

## Review comments

After the pull request is open, **Review comments** on the task shows the threads with file and
line. Comments by people with write access are preselected. The **Address** button starts a follow-up
on the same branch; when it finishes, write a short reply per thread and preview before sending.
AgentForge does not resolve threads; resolved ones are marked and not preselected. The replies the
follow-up wrote are filled into the fields for you to edit. If someone else pushed to the branch, it
stays theirs.

**Update branch** merges the base into the branch and pushes, without rewriting history. With
conflicts, **Resolve with an agent** starts a follow-up in the half-merged folder; its result goes
out through the usual preview. **Abandon the merge** puts the folder back.

## Review a pull request

On a repository's page, give a pull request number. A reviewer reads the changes as text: nothing
is checked out or run, also for forks. Edit the findings, then **Post as a comment**. AgentForge
never approves or merges.

## GitHub Enterprise Server

Set `AGENTFORGE_GITHUB_URL` to the server's `https://` address before starting AgentForge, and
`AGENTFORGE_GITHUB_CA_FILE` if it uses a private certificate authority. Certificate checks cannot
be switched off. When a token expires or is withdrawn, use **Replace token** in
**Integrations**.

## Start from a label

On a repository's page in **Integrations**, **Start from label** turns it on (link a folder
first). Every two minutes AgentForge looks for open issues with the label. A task starts
only when someone who can write to the repository set it, at most the chosen number a day and one
at a time. It runs as you and asks before every change, even where the repository or the project would allow
it without asking. So does every task that continues it.

The same form can **only add the issue to the task board**, limit the tokens label tasks use in a
day, and keep **one progress comment** on the issue. The comment needs "Comment: allowed", because
nobody is there to approve it.

### Webhooks (optional)

AgentForge asks GitHub by itself, so nothing has to reach it. If GitHub can reach your
installation, set a secret under **Integrations**, then add a webhook to the repository with the
address `https://agentforge.example.com/api/v1/webhooks/github`, content type JSON and the same
secret. The host must be in the allowed hosts. A delivery only makes AgentForge look sooner.

### Milestones and epics

A repository's page imports a milestone or an epic (by its issue number) as tasks on the board,
in "blocked by" order. Nothing starts. GitHub Projects are listed, read only.

Connected repositories are checked again in the background; **Check access and health again now
and then** in the repository's settings turns that off.
