import { useState } from "react";
import { ChevronLeft, ChevronRight, CircleCheck, CircleDot, MessageSquare } from "lucide-react";
import { api } from "../../api/client";
import type { Issue } from "../../api/types";
import { routeHref } from "../../hooks/useHashRoute";
import { useResource } from "../../hooks/useResource";
import { relativeTime } from "../../lib/format";
import { LoadError, LoadingState } from "../States";

export type IssueQuery = {
  repo: string;
  state: string;
  q: string;
  label: string;
  assignee: string;
  milestone: string;
};

type Props = {
  query: IssueQuery;
  page: number;
  isFiltered: boolean;
  onPage: (page: number) => void;
  onOpen: (number: number) => void;
  /** Issues ticked for the task board. */
  chosen: number[];
  onChoose: (number: number, isChosen: boolean) => void;
  onClear: () => void;
};

/**
 * One page of issues. Give it a `key` made of the query and page: a new question starts
 * empty, so the issues of another repository are never on screen while it loads.
 */
export function IssueList(props: Props) {
  const { query, page, isFiltered, chosen, onChoose, onPage, onOpen, onClear } = props;
  const { repo, ...filters } = query;
  // The question is fixed for the life of this list (see its key).
  const [load] = useState(() => () => api.listIssues(repo, { ...filters, page: String(page) }));
  const list = useResource(load);

  if (!list.data) {
    return list.error ? (
      <div className="stack">
        <LoadError message={list.error} onRetry={list.reload} />
        <p className="field__hint">
          If it keeps failing, check the token and its rights in{" "}
          <a href={routeHref.integrations}>Integrations</a>.
        </p>
      </div>
    ) : (
      <LoadingState label="Loading issues" rows={5} />
    );
  }
  const { issues, has_more } = list.data;
  return (
    <>
      <p className="visually-hidden" role="status">
        {issues.length} {issues.length === 1 ? "issue" : "issues"} on page {page}
      </p>
      {issues.length === 0 ? (
        <NoIssues query={query} page={page} isFiltered={isFiltered} onClear={onClear} />
      ) : (
        <ul className="issue-list" aria-label={`Issues of ${repo}`}>
          {issues.map((issue) => (
            <IssueRow
              key={issue.number}
              issue={issue}
              isChosen={chosen.includes(issue.number)}
              onChoose={(isChosen) => onChoose(issue.number, isChosen)}
              onOpen={() => onOpen(issue.number)}
            />
          ))}
        </ul>
      )}
      {(page > 1 || has_more) && (
        <nav className="pager" aria-label="Pages">
          <button
            type="button"
            className="btn"
            disabled={page === 1}
            onClick={() => onPage(page - 1)}
          >
            <ChevronLeft size={16} aria-hidden /> Previous
          </button>
          <span className="field__hint">Page {page}</span>
          <button
            type="button"
            className="btn"
            disabled={!has_more}
            onClick={() => onPage(page + 1)}
          >
            Next <ChevronRight size={16} aria-hidden />
          </button>
        </nav>
      )}
    </>
  );
}

function NoIssues({
  query,
  page,
  isFiltered,
  onClear,
}: Pick<Props, "query" | "page" | "isFiltered" | "onClear">) {
  if (isFiltered) {
    return (
      <div className="empty">
        <h2 className="empty__title">No issues match</h2>
        <p>Nothing in {query.repo} fits these filters.</p>
        <button type="button" className="btn" onClick={onClear}>
          Clear filters
        </button>
      </div>
    );
  }
  return (
    <div className="empty">
      <h2 className="empty__title">
        {page > 1 ? "No more issues" : query.state === "open" ? "No open issues" : "No issues"}
      </h2>
      <p>
        {page > 1
          ? "This page has only pull requests, which are not listed here."
          : `${query.repo} has nothing here to work on.`}
      </p>
    </div>
  );
}

type RowProps = {
  issue: Issue;
  isChosen: boolean;
  onChoose: (isChosen: boolean) => void;
  onOpen: () => void;
};

function IssueRow({ issue, isChosen, onChoose, onOpen }: RowProps) {
  const isOpen = issue.state === "open";
  const Icon = isOpen ? CircleDot : CircleCheck;
  return (
    <li className="issue-item">
      <label className="issue-item__choose">
        <input
          type="checkbox"
          aria-label={`Choose #${issue.number}`}
          checked={isChosen}
          onChange={(event) => onChoose(event.target.checked)}
        />
      </label>
      <button type="button" className="issue-row" onClick={onOpen}>
        <Icon size={16} aria-hidden className="issue-row__state" data-state={issue.state} />
        <span className="issue-row__main">
          <span dir="auto" className="issue-row__title">{issue.title}</span>
          <span className="issue-row__meta">
            <span>#{issue.number}</span>
            {!isOpen && <span>closed</span>}
            <span>by {issue.author}</span>
            <span>updated {relativeTime(issue.updated_at)}</span>
            {issue.assignees.length > 0 && <span>assigned to {issue.assignees.join(", ")}</span>}
            {issue.milestone && <span>milestone {issue.milestone}</span>}
          </span>
          {issue.labels.length > 0 && (
            <span className="issue-row__labels">
              {issue.labels.map((label) => (
                <span dir="auto" key={label} className="tag">
                  {label}
                </span>
              ))}
            </span>
          )}
        </span>
        {issue.comments > 0 && (
          <span className="issue-row__comments">
            <MessageSquare size={14} aria-hidden /> {issue.comments}
            <span dir="auto" className="visually-hidden">
              {issue.comments === 1 ? " comment" : " comments"}
            </span>
          </span>
        )}
      </button>
    </li>
  );
}
