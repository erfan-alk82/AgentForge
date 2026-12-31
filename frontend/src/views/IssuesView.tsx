import { useId, useState, type FormEvent } from "react";
import { FolderGit2, Search, SlidersHorizontal } from "lucide-react";
import { api } from "../api/client";
import type { Provider } from "../api/types";
import { BoardChoice } from "../components/github/BoardChoice";
import { IssueDrawer } from "../components/github/IssueDrawer";
import { IssueList } from "../components/github/IssueList";
import { LoadError, LoadingState } from "../components/States";
import { Select } from "../components/ui/Select";
import { routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";

const STATES = [
  { value: "open", label: "Open" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "Open and closed" },
];
const NO_FILTERS = { q: "", label: "", assignee: "", milestone: "" };
type Filters = typeof NO_FILTERS;
const MORE: [keyof Filters, string][] = [
  ["label", "Label"],
  ["assignee", "Assignee"],
  ["milestone", "Milestone"],
];

/** The issues of the project's repositories, and the way from one to a task. */
export function IssuesView({ providers = [] }: { providers?: readonly Provider[] }) {
  const repositories = useResource(api.listRepositories);
  const [picked, setPicked] = useKeptState("issues.repo", "");
  const [state, setState] = useKeptState("issues.state", "open");
  const [filters, setFilters] = useKeptState("issues.filters", NO_FILTERS);
  const [page, setPage] = useState(1);
  const [opened, setOpened] = useState<number | null>(null);
  const [chosen, setChosen] = useState<number[]>([]);
  const [pickedProvider, setProvider] = useState("");
  const provider = pickedProvider || (providers[0]?.id ?? "");

  const repos = repositories.data?.repos ?? [];
  const current = repos.find((r) => r.repo === picked) ?? repos[0];
  const query = { repo: current?.repo ?? "", state, ...filters };
  // Every change of the question starts at its first page again.
  const ask = (change: () => void) => {
    change();
    setPage(1);
  };

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Issues</h1>
          <p className="page__lede">Pick an issue and an agent works on it.</p>
        </div>
      </header>

      {!repositories.data && !repositories.error && <LoadingState label="Loading repositories" />}
      {!repositories.data && repositories.error && (
        <LoadError message={repositories.error} onRetry={repositories.reload} />
      )}
      {repositories.data && !current && (
        <div className="empty">
          <FolderGit2 size={24} aria-hidden />
          <h2 className="empty__title">No repository connected</h2>
          <p>Connect a GitHub repository to see its issues and start tasks from them.</p>
          <a className="btn btn--primary" href={routeHref.integrations}>
            Connect a repository
          </a>
        </div>
      )}

      {current && (
        <div className="stack">
          <IssueFilters
            repos={repos.map((r) => r.repo)}
            repo={current.repo}
            state={state}
            filters={filters}
            onRepo={(repo) =>
              ask(() => {
                setPicked(repo);
                setChosen([]);
              })
            }
            onState={(next) => ask(() => setState(next))}
            onFilters={(next) => ask(() => setFilters(next))}
          />
          <IssueList
            key={JSON.stringify([query, page])}
            query={query}
            page={page}
            isFiltered={Object.values(filters).some(Boolean)}
            onPage={setPage}
            onOpen={setOpened}
            chosen={chosen}
            onChoose={(number, isChosen) =>
              setChosen(isChosen ? [...chosen, number] : chosen.filter((other) => other !== number))
            }
            onClear={() => ask(() => setFilters(NO_FILTERS))}
          />
          {chosen.length > 0 && (
            <BoardChoice
              repo={current.repo}
              chosen={chosen}
              providers={providers}
              provider={provider}
              onProvider={setProvider}
              onAdded={() => setChosen([])}
            />
          )}
        </div>
      )}
      {opened !== null && current && (
        <IssueDrawer
          repo={current.repo}
          number={opened}
          workspace={current.workspace ?? null}
          providers={providers}
          provider={provider}
          onProvider={setProvider}
          onClose={() => setOpened(null)}
        />
      )}
    </div>
  );
}

type FilterProps = {
  repos: string[];
  repo: string;
  state: string;
  filters: Filters;
  onRepo: (repo: string) => void;
  onState: (state: string) => void;
  onFilters: (filters: Filters) => void;
};

function IssueFilters({ repos, repo, state, filters, onRepo, onState, onFilters }: FilterProps) {
  const id = useId();
  const used = MORE.filter(([key]) => filters[key]).length;
  const [typed, setTyped] = useState(filters);
  const [isOpen, setOpen] = useState(used > 0);
  // Cleared from outside (the empty list offers it): the fields follow.
  const [applied, setApplied] = useState(filters);
  if (applied !== filters) {
    setApplied(filters);
    setTyped(filters);
  }

  const search = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = Object.entries(typed).map(([key, value]) => [key, value.trim()]);
    onFilters(Object.fromEntries(trimmed) as Filters);
  };
  const field = (key: keyof Filters, label: string) => (
    <div className="field" key={key}>
      <label dir="auto" className="field__label" htmlFor={`${id}-${key}`}>
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        className="input"
        type={key === "q" ? "search" : "text"}
        value={typed[key]}
        onChange={(event) => setTyped({ ...typed, [key]: event.target.value })}
      />
    </div>
  );

  return (
    <form className="issue-filters" onSubmit={search} role="search" aria-label="Filter issues">
      <div className="issue-filters__main">
        <div className="field issue-filters__repo">
          <label className="field__label" htmlFor={`${id}-repo`}>
            Repository
          </label>
          <Select
            id={`${id}-repo`}
            value={repo}
            options={repos.map((value) => ({ value, label: value }))}
            onChange={onRepo}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-state`}>
            State
          </label>
          <Select id={`${id}-state`} value={state} options={STATES} onChange={onState} />
        </div>
        {field("q", "Search")}
        <button type="submit" className="btn btn--primary">
          <Search size={16} aria-hidden /> Search
        </button>
        <button
          type="button"
          className="btn"
          aria-expanded={isOpen}
          aria-controls={`${id}-more`}
          onClick={() => setOpen(!isOpen)}
        >
          <SlidersHorizontal size={16} aria-hidden /> Filters
          {used > 0 && <span className="count">{used}</span>}
        </button>
      </div>
      <div className="issue-filters__more" id={`${id}-more`} hidden={!isOpen}>
        {MORE.map(([key, label]) => field(key, label))}
        <p className="field__hint">Use the exact names from GitHub, then search.</p>
        {Object.values(filters).some(Boolean) && (
          <button type="button" className="btn btn--ghost" onClick={() => onFilters(NO_FILTERS)}>
            Clear filters
          </button>
        )}
      </div>
    </form>
  );
}
