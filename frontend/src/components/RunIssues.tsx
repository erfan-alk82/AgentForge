import { useEffect, useState } from "react";
import { CircleDot } from "lucide-react";
import { api } from "../api/client";
import { FinishTask } from "./FinishTask";
import type { AttachedIssue } from "../api/types";
import { issueName } from "../lib/issues";

type Shown = AttachedIssue & { changed: boolean };

/** The issues this task was given, and whether they changed since the agent read them. */
type Props = { runId: string; parentId: string | null; isDone: boolean };

export function RunIssues({ runId, parentId, isDone }: Props) {
  const [issues, setIssues] = useState<Shown[]>([]);

  useEffect(() => {
    let isCurrent = true;
    const load = async () => {
      const attached = await api.runIssues(runId);
      if (!isCurrent || !Array.isArray(attached)) return;
      setIssues(attached.map((issue) => ({ ...issue, changed: false })));
      const checked = await Promise.all(
        attached.map(async (issue) => {
          try {
            const now = await api.getIssue(issue.repo, issue.number);
            return { ...issue, changed: now.updated_at !== issue.updated_at };
          } catch {
            return { ...issue, changed: false }; // GitHub can't say: claim nothing
          }
        }),
      );
      if (isCurrent) setIssues(checked);
    };
    // Extra context: a task is readable without it.
    void load().catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [runId]);

  if (issues.length === 0) return null;
  return (
    <div className="stack">
    <ul className="tool-list" aria-label="GitHub issues of this task">
      {issues.map((issue) => (
        <li key={issueName(issue)}>
          <CircleDot size={14} aria-hidden />
          <a href={issue.url} target="_blank" rel="noopener noreferrer">
            {issueName(issue)} {issue.title}
          </a>
          {issue.changed && <span className="badge">Changed since the agent read it</span>}
        </li>
      ))}
    </ul>
      {isDone && new Set(issues.map((i) => i.repo)).size === 1 && <FinishTask runId={runId} parentId={parentId} />}
    </div>
  );
}
