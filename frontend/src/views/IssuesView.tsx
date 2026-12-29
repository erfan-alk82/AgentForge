import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { ExternalLink, Play } from "lucide-react";
import { api } from "../api/client";
import type { Issue, IssueDetail } from "../api/types";
import { Drawer } from "../components/Drawer";
import { LoadError, LoadingState } from "../components/States";
import { Select } from "../components/ui/Select";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { saveDraft } from "../lib/draft";
import { issueName } from "../lib/issues";

const STATES = [
  { value: "open", label: "Open" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "All" },
];
const NO_FILTERS = { q: "", label: "", assignee: "", milestone: "" };

/** The issues of the project's repositories, and the way from one to a task. */
export function IssuesView() {
  const id = useId();
  const repositories = useResource(api.listRepositories);
  const [picked, setPicked] = useState("");
  const [state, setState] = useState("open");
  const [typed, setTyped] = useState(NO_FILTERS);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [page, setPage] = useState(1);
  const [opened, setOpened] = useState<number | null>(null);
  const repo = picked || (repositories.data?.repos[0]?.repo ?? "");

  const load = useCallback(
    () =>
      repo
        ? api.listIssues(repo, { ...filters, state, page: String(page) })
        : Promise.resolve(null),
    [repo, filters, state, page],
  );
  const list = useResource(load);
  useEffect(() => {
    void list.reload();
    // Only a change of what is asked for asks again.
  }, [load]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = (event: FormEvent) => {
    event.preventDefault();
    setFilters(typed);
    setPage(1);
  };
  const field = (key: keyof typeof NO_FILTERS, label: string) => (
    <div className="field">
      <label className="field__label" htmlFor={`${id}-${key}`}>
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        className="input"
        value={typed[key]}
        onChange={(e) => setTyped({ ...typed, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Issues</h1>
          <p className="page__lede">Pick an issue and an agent works on it.</p>
        </div>
      </header>

      {repositories.loading && !repositories.data && <LoadingState label="Loading repositories" />}
      {repositories.error && !repositories.data && (
        <LoadError message={repositories.error} onRetry={() => void repositories.reload()} />
      )}
      {repositories.data?.repos.length === 0 && (
        <p className="field__hint">
          No repository is connected. <a href={routeHref.integrations}>Connect one</a>.
        </p>
      )}

      {repo && (
        <>
          <form className="panel issue-filters" onSubmit={search} aria-label="Filter issues">
            <div className="field">
              <label className="field__label" htmlFor={`${id}-repo`}>
                Repository
              </label>
              <Select
                id={`${id}-repo`}
                value={repo}
                options={(repositories.data?.repos ?? []).map((r) => ({
                  value: r.repo,
                  label: r.repo,
                }))}
                onChange={(value) => {
                  setPicked(value);
                  setPage(1);
                }}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-state`}>
                State
              </label>
              <Select
                id={`${id}-state`}
                value={state}
                options={STATES}
                onChange={(value) => {
                  setState(value);
                  setPage(1);
                }}
              />
            </div>
            {field("q", "Search")}
            {field("label", "Label")}
            {field("assignee", "Assignee")}
            {field("milestone", "Milestone")}
            <div className="form-actions">
              <button type="submit" className="btn btn--primary">
                Search
              </button>
            </div>
          </form>

          {list.error && <LoadError message={list.error} onRetry={() => void list.reload()} />}
          {list.loading && !list.data && <LoadingState label="Loading issues" />}
          {list.data && list.data.issues.length === 0 && (
            <p className="field__hint">No issues match.</p>
          )}
          <ul className="tool-list">
            {list.data?.issues.map((issue) => (
              <li key={issue.number} className="stack">
                <button type="button" className="btn" onClick={() => setOpened(issue.number)}>
                  #{issue.number} {issue.title}
                </button>
                <span className="field__hint">{summary(issue)}</span>
              </li>
            ))}
          </ul>
          {list.data && (page > 1 || list.data.has_more) && (
            <div className="form-actions">
              <button
                type="button"
                className="btn"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <span className="field__hint">Page {page}</span>
              <button
                type="button"
                className="btn"
                disabled={!list.data.has_more}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
      {opened !== null && (
        <IssueDrawer repo={repo} number={opened} onClose={() => setOpened(null)} />
      )}
    </div>
  );
}

function summary(issue: Issue): string {
  return [
    issue.state,
    `by ${issue.author}`,
    issue.labels.join(", "),
    issue.assignees.length ? `assigned to ${issue.assignees.join(", ")}` : "",
    issue.comments ? `${issue.comments} comments` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

function warnings(issue: IssueDetail): string[] {
  const found = [];
  if (issue.assigned_to_other) found.push(`Assigned to ${issue.assignees.join(", ")}.`);
  const open = issue.pulls.filter((p) => p.state === "open");
  if (open.length) {
    found.push(`Already has an open pull request: ${open.map((p) => `#${p.number}`).join(", ")}.`);
  }
  return found;
}

type DrawerProps = { repo: string; number: number; onClose: () => void };

function IssueDrawer({ repo, number, onClose }: DrawerProps) {
  const load = useCallback(() => api.getIssue(repo, number), [repo, number]);
  const issue = useResource(load);
  const found = issue.data;

  const work = () => {
    if (!found) return;
    saveDraft({
      task: `Resolve ${issueName(found)}: ${found.title}`,
      mode: "single",
      issues: [{ repo: found.repo, number: found.number }],
    });
    navigate(routeHref.newTask);
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title={found ? `#${found.number} ${found.title}` : `#${number}`}
      description={found ? summary(found) : undefined}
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
      {issue.loading && !found && <LoadingState label="Loading the issue" />}
      {issue.error && !found && (
        <LoadError message={issue.error} onRetry={() => void issue.reload()} />
      )}
      {found && (
        <div className="stack">
          {warnings(found).map((text) => (
            <div key={text} className="notice" role="status">
              {text}
            </div>
          ))}
          <p className="issue__text">{found.body || "No description."}</p>
          {found.discussion.map((comment, index) => (
            <div key={index}>
              <h3 className="section-title">{comment.author}</h3>
              <p className="issue__text">{comment.body}</p>
            </div>
          ))}
          <a href={found.url} target="_blank" rel="noopener noreferrer">
            Open on GitHub <ExternalLink size={14} aria-hidden />
          </a>
        </div>
      )}
    </Drawer>
  );
}
