import { useState } from "react";
import { Download } from "lucide-react";
import { api } from "../api/client";
import type { AuditEntry } from "../api/types";
import { useResource } from "../hooks/useResource";
import { relativeTime } from "../lib/format";
import { LoadError, LoadingState, StaleNotice } from "./States";

/** What agents did in the current project. Shown to its owner. */
export function AuditPanel() {
  const projects = useResource(api.projects);
  const isOwner =
    Array.isArray(projects.data) &&
    projects.data.some((project) => project.current && project.role === "owner");
  return isOwner ? <AuditLog /> : null;
}

function AuditLog() {
  const log = useResource(api.auditActions);
  const [isRefreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    setRefreshing(true);
    await log.reload();
    setRefreshing(false);
  };
  return (
    <section className="panel stack" aria-labelledby="audit-title">
      <h2 className="panel__title" id="audit-title">
        Agent actions <span className="field__hint">· latest 100</span>
      </h2>
      <div className="form-actions">
        {(["csv", "json"] as const).map((format) => (
          <a key={format} className="btn" href={`/api/v1/audit/export?format=${format}`} download>
            <Download size={14} aria-hidden /> Export {format.toUpperCase()}
          </a>
        ))}
        <button type="button" className="btn" disabled={isRefreshing} onClick={() => void refresh()}>
          {isRefreshing ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {log.error && !log.data && <LoadError message={log.error} onRetry={log.reload} />}
      {log.loading && !log.data && <LoadingState label="Loading the audit log…" />}
      {log.error && log.data && <StaleNotice onRetry={log.reload} />}
      {log.data && <AuditTable entries={log.data} />}
    </section>
  );
}

export function AuditTable({ entries }: { entries: AuditEntry[] }) {
  if (entries.length === 0) {
    return <p className="field__hint">Nothing yet. Changes and commands by agents appear here.</p>;
  }
  return (
    <div className="audit-scroll" tabIndex={0} role="region" aria-label="Agent actions">
      <table className="data-table data-table--text data-table--wide">
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Who</th>
            <th scope="col">Action</th>
            <th scope="col">Decision</th>
            <th scope="col">Result</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td>
                <time dateTime={entry.at} title={new Date(entry.at).toLocaleString()}>
                  {relativeTime(entry.at)}
                </time>
              </td>
              <td>
                {entry.actor}
                {entry.agent && <span className="field__hint"> · {entry.agent}</span>}
              </td>
              <th scope="row">
                <a href={`#/runs/${entry.run_id}`}>{entry.action}</a>
                <code className="mono audit-detail">{entry.detail}</code>
              </th>
              <td>
                {entry.decision || "—"}
                {entry.approved_by && <span className="field__hint"> by {entry.approved_by}</span>}
              </td>
              <td>
                {entry.outcome.replaceAll("_", " ")}
                {entry.duration_ms > 0 && (
                  <span className="field__hint"> · {(entry.duration_ms / 1000).toFixed(1)} s</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
