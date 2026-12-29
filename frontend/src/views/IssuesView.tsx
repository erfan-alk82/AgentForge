import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { ExternalLink, Play } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Issue, IssueDetail, IssueWork, Provider } from "../api/types";
import { ClaimIssue } from "../components/ClaimIssue";
import { Drawer } from "../components/Drawer";
import { LoadError, LoadingState } from "../components/States";
import { Select } from "../components/ui/Select";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { saveDraft } from "../lib/draft";
import { issueName } from "../lib/issues";
import { toast } from "../lib/toast";
import { PullStatus } from "../components/PullStatus";

const STATES = [
  { value: "open", label: "Open" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "All" },
];
const NO_FILTERS = { q: "", label: "", assignee: "", milestone: "" };

/** The issues of the project's repositories, and the way from one to a task. */
export function IssuesView({ providers = [] }: { providers?: readonly Provider[] }) {
  const id = useId();
  const repositories = useResource(api.listRepositories);
  const [picked, setPicked] = useState("");
  const [state, setState] = useState("open");
  const [typed, setTyped] = useState(NO_FILTERS);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [page, setPage] = useState(1);
  const [opened, setOpened] = useState<number | null>(null);
  const [chosen, setChosen] = useState<number[]>([]);
  const [chosenProvider, setProvider] = useState("");
  const provider = chosenProvider || (providers[0]?.id ?? "");
  const [boardError, setBoardError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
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

  const addToBoard = async () => {
    setAdding(true);
    setBoardError(null);
    try {
      const tasks = await api.addIssuesToBoard(repo, chosen, provider);
      toast(`${tasks.length} on the task board`);
      setChosen([]);
      navigate(routeHref.specs);
    } catch (err) {
      setBoardError(errorMessage(err));
    } finally {
      setAdding(false);
    }
  };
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
                  setChosen([]);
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
                <div className="form-actions">
                  <input
                    type="checkbox"
                    aria-label={`Choose #${issue.number}`}
                    checked={chosen.includes(issue.number)}
                    onChange={(e) =>
                      setChosen(
                        e.target.checked
                          ? [...chosen, issue.number]
                          : chosen.filter((n) => n !== issue.number),
                      )
                    }
                  />
                  <button type="button" className="btn" onClick={() => setOpened(issue.number)}>
                    #{issue.number} {issue.title}
                  </button>
                </div>
                <span className="field__hint">{summary(issue)}</span>
              </li>
            ))}
          </ul>
          {chosen.length > 0 && (
            <div className="panel stack" role="region" aria-label="Chosen issues">
              <ProviderChoice providers={providers} value={provider} onChange={setProvider} />
              {boardError && (
                <div className="notice notice--error" role="alert">
                  {boardError}
                </div>
              )}
              <p className="field__hint">
                Each becomes a task without a specification. An issue waits for the chosen issues
                that block it. Nothing starts.
              </p>
              <div className="form-actions">
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={adding || !provider}
                  onClick={() => void addToBoard()}
                >
                  Add {chosen.length} to the task board
                </button>
              </div>
            </div>
          )}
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
        <IssueDrawer
          repo={repo}
          number={opened}
          providers={providers}
          provider={provider}
          onProvider={setProvider}
          onClose={() => setOpened(null)}
        />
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

type ProviderProps = {
  providers: readonly Provider[];
  value: string;
  onChange: (id: string) => void;
};

function ProviderChoice({ providers, value, onChange }: ProviderProps) {
  const id = useId();
  if (providers.length === 0) {
    return (
      <p className="field__hint">
        <a href={routeHref.providers}>Add an AI provider</a> to make tasks from issues.
      </p>
    );
  }
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        AI provider
      </label>
      <Select
        id={id}
        value={value}
        options={providers.map((p) => ({ value: p.id, label: p.name }))}
        onChange={onChange}
      />
    </div>
  );
}

type DrawerProps = {
  repo: string;
  number: number;
  providers: readonly Provider[];
  provider: string;
  onProvider: (id: string) => void;
  onClose: () => void;
};

function IssueDrawer({ repo, number, providers, provider, onProvider, onClose }: DrawerProps) {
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
      const [task] = await api.addIssuesToBoard(repo, [number], provider);
      if (task.status !== "todo") {
        return task.run_id ? routeHref.run(task.run_id) : routeHref.specs;
      }
      const started = await api.startTask(task.id);
      return started.run_id ? routeHref.run(started.run_id) : routeHref.specs;
    });
  const plan = () =>
    run("plan", async () => {
      await api.planIssue(repo, number, provider);
      return routeHref.specs;
    });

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
          {error && (
            <div className="notice notice--error" role="alert">
              {error}
            </div>
          )}
          <ProviderChoice providers={providers} value={provider} onChange={onProvider} />
          {belonging.data && <Belonging work={belonging.data} />}
          <ClaimIssue repo={repo} number={number} />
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

function Belonging({ work }: { work: IssueWork }) {
  const count = work.tasks.length + work.runs.length + work.specs.length;
  return (
    <section aria-label="In AgentForge">
      <p className="field__hint">{work.reason}</p>
      {count > 0 && (
        <ul className="tool-list">
          {work.specs.map((spec) => (
            <li key={spec.id}>
              <a href={routeHref.specs}>Specification: {spec.title}</a> · {spec.status}
            </li>
          ))}
          {work.tasks
            .filter((task) => !task.run_id)
            .map((task) => (
              <li key={task.id}>
                <a href={routeHref.specs}>On the task board</a> · {task.status}
              </li>
            ))}
          {work.runs.map((run) => (
            <li key={run.id}>
              <a href={routeHref.run(run.id)}>{run.task}</a> · {run.status}
              {run.status === "completed" && <PullStatus runId={run.id} />}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
