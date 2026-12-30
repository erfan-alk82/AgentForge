import { useCallback } from "react";
import { AlertTriangle, ExternalLink, Play } from "lucide-react";
import { api } from "../../api/client";
import type { IssueDetail } from "../../api/types";
import { navigate, routeHref } from "../../hooks/useHashRoute";
import { useResource } from "../../hooks/useResource";
import { saveDraft } from "../../lib/draft";
import { relativeTime } from "../../lib/format";
import { issueName } from "../../lib/issues";
import { Drawer } from "../Drawer";
import { LoadError, LoadingState } from "../States";

type Props = {
  repo: string;
  number: number;
  /** The folder linked to the repository: the task starts there. */
  workspace: string | null;
  onClose: () => void;
};

/** Reads one issue, and starts a task from it. */
export function IssueDrawer({ repo, number, workspace, onClose }: Props) {
  const load = useCallback(() => api.getIssue(repo, number), [repo, number]);
  const issue = useResource(load);
  const found = issue.data;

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
          <button type="button" className="btn btn--primary" disabled={!found} onClick={work}>
            <Play size={16} aria-hidden /> Work on this issue
          </button>
        </>
      }
    >
      {!found && !issue.error && <LoadingState label="Loading the issue" rows={4} />}
      {!found && issue.error && <LoadError message={issue.error} onRetry={issue.reload} />}
      {found && <IssueText issue={found} workspace={workspace} />}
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
          <AlertTriangle size={16} aria-hidden /> <span>{text}</span>
        </div>
      ))}
      <div className="issue-facts">
        <span className="badge" data-status={issue.state === "open" ? "running" : "completed"}>
          {issue.state === "open" ? "Open" : "Closed"}
        </span>
        {issue.labels.map((label) => (
          <span key={label} className="tag">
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
        <strong>{author}</strong> <span className="field__hint">{note}</span>
      </p>
      <p className="github-text">{body.trim() || "No description."}</p>
    </li>
  );
}
