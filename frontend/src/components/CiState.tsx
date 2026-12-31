import type { CiSummary } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";

/** The words and badge tone for where a pull request's checks stand. */
function summary(ci: CiSummary): { label: string; tone?: string } {
  if (ci.status === "passed") return { label: "Checks passed", tone: "completed" };
  if (ci.status === "handed_over") return { label: "Checks need you", tone: "failed" };
  if (ci.status === "closed") return { label: "Pull request closed" };
  if (ci.status === "fixing") return { label: "Fixing checks", tone: "running" };
  if (ci.outcome === "failed") return { label: "Checks failing", tone: "failed" };
  if (ci.outcome === "not_run") return { label: "Checks did not run", tone: "awaiting_approval" };
  return { label: "Waiting for checks", tone: "running" };
}

export function CiState({ ci }: { ci: CiSummary }) {
  const { label, tone } = summary(ci);
  const failed = ci.checks.filter((check) => check.outcome === "failed");
  return (
    <p className="provider-row__meta">
      <span dir="auto" className="badge" data-status={tone}>
        {label}
      </span>
      {ci.detail && ci.status !== "passed" && <span dir="auto">{ci.detail}</span>}
      {failed.map((check) =>
        check.url.startsWith("https://") ? (
          <a dir="auto" key={check.url} href={check.url} target="_blank" rel="noreferrer">
            {check.name}
          </a>
        ) : (
          <span dir="auto" key={check.name}>{check.name}</span>
        ),
      )}
      {ci.fix_run_id && <a href={routeHref.run(ci.fix_run_id)}>Open the fix</a>}
    </p>
  );
}
