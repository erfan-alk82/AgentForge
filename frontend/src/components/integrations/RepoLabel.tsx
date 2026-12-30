import { useCallback } from "react";
import { api } from "../../api/client";
import { useResource } from "../../hooks/useResource";
import { LabelStart } from "../LabelStart";
import { LoadError } from "../States";

/** Whether labelled issues start tasks by themselves, and the way to change it. */
export function RepoLabel({ repo, hasFolder }: { repo: string; hasFolder: boolean }) {
  const load = useCallback(() => api.labelRule(repo), [repo]);
  const rule = useResource(load);
  return (
    <section className="panel stack" aria-labelledby="repo-label">
      <div className="integration__head">
        <h2 className="panel__title integration__title" id="repo-label">
          Tasks from labelled issues
        </h2>
        {rule.data && (
          <span className="badge" data-status={rule.data.enabled ? "completed" : undefined}>
            {rule.data.enabled ? "On" : "Off"}
          </span>
        )}
        {(hasFolder || rule.data?.enabled) && (
          <div className="integration__actions">
            <LabelStart repo={repo} onClosed={() => void rule.reload()} />
          </div>
        )}
      </div>
      {rule.error && !rule.data && <LoadError message={rule.error} onRetry={rule.reload} />}
      <p className="field__hint">
        {rule.data?.enabled
          ? `An issue labelled “${rule.data.label}” ${rule.data.mode === "board" ? "goes onto the task board" : "starts a task"}, at most ${rule.data.per_day} a day. Today: ${rule.data.started_today}.`
          : "Set a label on an issue and AgentForge starts a task for it."}
        {!hasFolder && " Link a folder below first: the task needs one to work in."}
      </p>
      {rule.data?.enabled && rule.data.last && <p className="field__hint">{rule.data.last}</p>}
    </section>
  );
}
