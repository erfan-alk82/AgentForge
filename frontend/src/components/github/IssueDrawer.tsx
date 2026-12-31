import { useCallback, useState } from "react";
import { AlertTriangle, ExternalLink, Play } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { IssueDetail, Provider } from "../../api/types";
import { navigate, routeHref } from "../../hooks/useHashRoute";
import { useResource } from "../../hooks/useResource";
import { saveDraft } from "../../lib/draft";
import { relativeTime } from "../../lib/format";
import { issueName } from "../../lib/issues";
import { showSpec, showTaskBoard } from "../../lib/specs";
import { ClaimIssue } from "../ClaimIssue";
import { Drawer } from "../Drawer";
import { LoadError, LoadingState } from "../States";
import { IssueWork } from "./IssueWork";
import { ProviderChoice } from "./ProviderChoice";

type Props = {
  repo: string;
  number: number;
  /** The folder linked to the repository: the task starts there. */
  workspace: string | null;
  providers: readonly Provider[];
  provider: string;
  onProvider: (id: string) => void;
  onClose: () => void;
};

/** Reads one issue, and starts a task from it. */
export function IssueDrawer(props: Props) {
  const { repo, number, workspace, providers, provider, onProvider, onClose } = props;
  const load = useCallback(() => api.getIssue(repo, number), [repo, number]);
  const issue = useResource(load);
  const found = issue.data;

  const loadWork = useCallback(() => api.issueWork(repo, number), [repo, number]);
  const belonging = useResource(loadWork);
  const [busy, setBusy] = useState<"quick" | "plan" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (kind: "quick" | "plan", step: () => Promise<string>) => {
    setBusy(kind);
    setError(null);
    try {
      navigate(await step());
    } catch (err) {
      setError(errorMessage(err));
      await belonging.reload();
    } finally {
      setBusy(null);
    }
  };
  const quick = () =>
    run("quick", async () => {
      let [task] = await api.addIssuesToBoard(repo, [number], provider);
      if (task.status === "todo") task = await api.startTask(task.id);
      if (task.run_id) return routeHref.run(task.run_id);
      showTaskBoard();
      return routeHref.specs;
    });
  const plan = () =>
    run("plan", async () => {
      const spec = await api.planIssue(repo, number, provider);
      if (spec?.spec_id) showSpec(spec.spec_id);
      return routeHref.specs;
    });

  const work = () => {
    if (!found) return;
    saveDraft({
      task: `Resolve ${issueName(found)}: ${found.title}`,
      mode: "single",
      ...(workspace ? { workspacePath: workspace } : {}),
      issues: [{ repo: found.repo, number: found.number }],
    });
    navigate(routeHref.newTask);
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title={found ? found.title : `Issue #${number}`}
      description={`${repo}#${number}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          <button type="button" className="btn" disabled={!found} onClick={work}>
            <Play size={16} aria-hidden /> Work on this issue
          </button>
          {(["quick", "plan"] as const).map((kind) => (
            <button
              key={kind}
              type="button"
              className={`btn ${
                belonging.data?.suggestion === (kind === "plan" ? "planned" : "quick")
                  ? "btn--primary"
                  : ""
              }`}
              disabled={!found || !provider || busy !== null}
              aria-busy={busy === kind}
              onClick={() => void (kind === "quick" ? quick() : plan())}
            >
              {kind === "quick" ? "Quick task" : "Plan it"}
            </button>
          ))}
        </>
      }
    >
      {!found && !issue.error && <LoadingState label="Loading the issue" rows={4} />}
      {!found && issue.error && <LoadError message={issue.error} onRetry={issue.reload} />}
      {found && (
        <>
          {error && (
            <div dir="auto" className="notice notice--error" role="alert">
              {error}
            </div>
          )}
          <ProviderChoice providers={providers} value={provider} onChange={onProvider} />
          {belonging.data && <IssueWork work={belonging.data} />}
          <IssueText issue={found} workspace={workspace} />
          <ClaimIssue repo={repo} number={number} />
        </>
      )}
    </Drawer>
  );
}

function warnings(issue: IssueDetail, workspace: string | null): string[] {
  const open = issue.pulls.filter((pull) => pull.state === "open");
  return [
    issue.assigned_to_other && `Assigned to ${issue.assignees.join(", ")}.`,
    open.length > 0 &&
      `Already has an open pull request: ${open.map((p) => `#${p.number}`).join(", ")}.`,
    issue.state !== "open" && "This issue is closed.",
    !workspace &&
      "No folder is linked to this repository. Choose the folder with its clone when you start the task.",
  ].filter((text): text is string => Boolean(text));
}

function IssueText({ issue, workspace }: { issue: IssueDetail; workspace: string | null }) {
  return (
    <>
      {warnings(issue, workspace).map((text) => (
        <div key={text} className="notice">
          <AlertTriangle size={16} aria-hidden /> <span dir="auto">{text}</span>
        </div>
      ))}
      <div className="issue-facts">
        <span className="badge" data-status={issue.state === "open" ? "running" : "completed"}>
          {issue.state === "open" ? "Open" : "Closed"}
        </span>
        {issue.labels.map((label) => (
          <span dir="auto" key={label} className="tag">
            {label}
          </span>
        ))}
        <a href={issue.url} target="_blank" rel="noopener noreferrer">
          Open on GitHub <ExternalLink size={13} aria-hidden />
        </a>
      </div>
      <ol className="talk" aria-label="Discussion">
        <Said author={issue.author} note="opened the issue" body={issue.body} />
        {issue.discussion.map((comment, index) => (
          <Said
            key={index}
            author={comment.author}
            note={relativeTime(comment.created_at)}
            body={comment.body}
          />
        ))}
      </ol>
    </>
  );
}

/** Text written on GitHub: shown as typed, never as markup. */
function Said({ author, note, body }: { author: string; note: string; body: string }) {
  return (
    <li className="talk__item">
      <p className="talk__head">
        <strong>{author}</strong> <span dir="auto" className="field__hint">{note}</span>
      </p>
      <p dir="auto" className="github-text">{body.trim() || "No description."}</p>
    </li>
  );
}
