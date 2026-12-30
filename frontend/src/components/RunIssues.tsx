import { useCallback, useEffect, useState } from "react";
import { CircleDot, ExternalLink } from "lucide-react";
import { api } from "../api/client";
import type { AttachedIssue } from "../api/types";
import { useResource } from "../hooks/useResource";
import { issueName } from "../lib/issues";
import { FinishTask } from "./FinishTask";
import { LoadError } from "./States";

type Props = { runId: string; parentId: string | null; isDone: boolean };

/** The issues this task was given, whether they changed since, and the way to a pull request. */
export function RunIssues({ runId, parentId, isDone }: Props) {
  const attached = useResource(useCallback(() => api.runIssues(runId), [runId]));
  const issues = Array.isArray(attached.data) ? attached.data : [];
  const changed = useChanged(attached.data);

  if (attached.error && !attached.data) {
    return <LoadError message={`Couldn’t load the issues of this task. ${attached.error}`} onRetry={attached.reload} />;
  }
  if (issues.length === 0) return null;
  const isOneRepo = new Set(issues.map((issue) => issue.repo)).size === 1;
  return (
    <section className="panel run-issues" aria-label="GitHub issues of this task">
      <ul className="run-issues__list">
        {issues.map((issue) => (
          <li key={issueName(issue)}>
            <CircleDot size={16} aria-hidden />
            <span className="run-issues__text">
              <a href={issue.url} target="_blank" rel="noopener noreferrer">
                {issue.title} <ExternalLink size={12} aria-hidden />
              </a>
              <span className="field__hint mono">{issueName(issue)}</span>
              {changed.includes(issueName(issue)) && (
                <span className="field__hint run-issues__changed">
                  Edited on GitHub after the agent read it.
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {isDone && isOneRepo && <FinishTask runId={runId} parentId={parentId} />}
      {isDone && !isOneRepo && (
        <p className="field__hint">
          These issues belong to different repositories, so commit and push this work yourself.
        </p>
      )}
    </section>
  );
}

/** Names of the issues edited since the task read them. Claims nothing when GitHub can't say. */
function useChanged(attached: AttachedIssue[] | undefined): string[] {
  const [changed, setChanged] = useState<string[]>([]);
  useEffect(() => {
    if (!Array.isArray(attached)) return;
    let isCurrent = true;
    const check = async (issue: AttachedIssue) => {
      const now = await api.getIssue(issue.repo, issue.number);
      return now.updated_at !== issue.updated_at ? issueName(issue) : null;
    };
    void Promise.allSettled(attached.map(check)).then((results) => {
      if (!isCurrent) return;
      setChanged(results.flatMap((r) => (r.status === "fulfilled" && r.value ? [r.value] : [])));
    });
    return () => {
      isCurrent = false;
    };
  }, [attached]);
  return changed;
}
