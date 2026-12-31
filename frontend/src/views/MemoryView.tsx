import { useCallback, useEffect, useId, useRef, useState } from "react";
import { BookMarked, Check, Plus, Search, X } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadingState } from "../components/States";
import { ClearButton } from "../components/ui/ClearButton";
import { Select } from "../components/ui/Select";
import type { MemoryItem, MemoryKind, MemoryList, MemoryStatus, Workspace } from "../api/types";
import { MemoryCreate } from "../components/MemoryCreate";
import { MemoryDetail } from "../components/MemoryDetail";
import { MemoryRecall } from "../components/MemoryRecall";
import type { Resource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { relativeTime } from "../lib/format";
import { confidenceLabel, KIND_LABEL, MEMORY_KINDS, sourceLabel, STATUS_LABEL } from "../lib/memory";

type Props = { workspaces: Resource<Workspace[]> };

const SEARCH_DELAY_MS = 250;
const STATUS_FILTERS: { value: MemoryStatus | ""; label: string }[] = [
  { value: "", label: "What agents see" },
  { value: "proposed", label: "Waiting for you" },
  { value: "superseded", label: "Replaced" },
];

const isVisibleToAgents = (item: MemoryItem) =>
  item.status === "active" || item.status === "disputed";

export function MemoryView({ workspaces }: Props) {
  const id = useId();
  const list = workspaces.data ?? [];
  const [chosen, setChosen] = useState<string | null>(null);
  const workspace = chosen ?? list.find((w) => w.is_default)?.path ?? list[0]?.path ?? null;
  const [kind, setKind] = useState<MemoryKind | null>(null);
  const [status, setStatus] = useState<MemoryStatus | "">("");
  const [query, setQuery] = useState("");
  const [data, setData] = useState<MemoryList | null>(null);
  const [waiting, setWaiting] = useState<MemoryItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [isCreating, setCreating] = useState(false);

  // Only the newest request may update the page; older answers arrive late when typing.
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (!workspace) return;
    const request = ++latest.current;
    try {
      const filters = { kind: kind ?? undefined, status: status || undefined, q: query.trim() };
      const [shown, proposed] = await Promise.all([
        api.listMemory(workspace, filters),
        api.listMemory(workspace, { status: "proposed" }),
      ]);
      if (request !== latest.current) return;
      const items = status ? shown.items : shown.items.filter(isVisibleToAgents);
      setData({ ...shown, items });
      setWaiting(proposed.items);
      setError(null);
    } catch (err) {
      if (request === latest.current) setError(errorMessage(err));
    }
  }, [workspace, kind, status, query]);

  const chooseWorkspace = (path: string) => {
    setChosen(path);
    setOpenId(null);
    setData(null);
    setWaiting([]);
  };

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), query ? SEARCH_DELAY_MS : 0);
    return () => window.clearTimeout(timer);
  }, [load, query]);

  const decide = async (item: MemoryItem, isConfirmed: boolean) => {
    if (!isConfirmed) {
      const confirmed = await confirmAction({
        message: `Discard “${item.title}”? The proposal is deleted.`,
        confirmLabel: "Discard proposal",
        tone: "danger",
      });
      if (!confirmed) return;
    }
    try {
      if (isConfirmed) await api.updateMemory(item.id, { status: "active" });
      else await api.deleteMemory(item.id);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const isFiltered = Boolean(kind || status || query.trim());

  return (
    <div className="page page--wide memory-page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Memory</h1>
          <p className="page__lede">
            What agents know about a workspace: decisions, mistakes and their fixes, important
            files. Every item keeps its source, and agents read it as data, never as instructions.
            Share an item to give it to the whole project.
          </p>
        </div>
        {workspace && (
          <button type="button" className="btn btn--primary" onClick={() => setCreating(true)}>
            <Plus size={14} aria-hidden /> New memory
          </button>
        )}
      </header>

      {workspaces.loading && !workspaces.data && <LoadingState label="Loading workspaces…" />}
      {workspaces.error && !workspace && (
        <p className="notice notice--error" role="alert">
          Couldn’t load workspaces: {workspaces.error}
        </p>
      )}
      {!workspaces.loading && !workspaces.error && !workspace && (
        <div className="empty">
          <p className="empty__title">No workspace yet</p>
          <p className="field__hint">Memory belongs to a workspace. Add a folder first.</p>
          <a className="btn" href="#/workspaces">
            Open workspaces
          </a>
        </div>
      )}

      {workspace && (
        <>
          <div className="memory-toolbar">
            <div className="field memory-toolbar__workspace">
              <label className="field__label" htmlFor={`${id}-ws`}>
                Workspace
              </label>
              <Select
                id={`${id}-ws`}
                value={workspace}
                options={list.map((w) => ({ value: w.path, label: w.name }))}
                onChange={chooseWorkspace}
              />
            </div>
            {data && (
              <p className="field__hint">
                Ranked by the {data.engine === "rust" ? "Rust" : "Python"} engine
              </p>
            )}
          </div>

          {waiting.length > 0 && status !== "proposed" && (
            <section className="memory-waiting" aria-labelledby={`${id}-waiting`}>
              <h2 className="memory-waiting__title" id={`${id}-waiting`}>
                {waiting.length} waiting for you
              </h2>
              <p className="field__hint">
                Agents proposed these but weren’t sure, or they conflict with what’s recorded.
                Agents won’t see them until you confirm.
              </p>
              <ul className="memory-waiting__list">
                {waiting.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className="memory-waiting__open"
                      onClick={() => setOpenId(item.id)}
                    >
                      <span dir="auto" className="memory-kind" data-kind={item.kind}>
                        {KIND_LABEL[item.kind]}
                      </span>
                      <span dir="auto" className="memory-waiting__name">{item.title}</span>
                      <span className="field__hint">from {sourceLabel(item.source)}</span>
                    </button>
                    <span className="memory-waiting__actions">
                      <button
                        type="button"
                        className="btn btn--approve"
                        aria-label={`Confirm “${item.title}”`}
                        onClick={() => void decide(item, true)}
                      >
                        <Check size={14} aria-hidden /> Confirm
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost"
                        aria-label={`Discard “${item.title}”`}
                        onClick={() => void decide(item, false)}
                      >
                        <X size={14} aria-hidden /> Discard
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="memory-layout">
            <section className="memory-main" aria-label="Memory items">
              <div className="memory-filters">
                <div className="memory-search">
                  <Search size={14} aria-hidden />
                  <label className="visually-hidden" htmlFor={`${id}-q`}>
                    Search memory
                  </label>
                  <input
                    id={`${id}-q`}
                    className="input"
                    type="search"
                    value={query}
                    placeholder="Search titles, details and files"
                    onChange={(e) => setQuery(e.target.value)}
                  />
                  <ClearButton value={query} onClear={() => setQuery("")} />
                </div>
                <label className="visually-hidden" htmlFor={`${id}-status`}>
                  Show
                </label>
                <Select
                  id={`${id}-status`}
                  className="memory-filters__status"
                  value={status}
                  options={STATUS_FILTERS.map((f) => ({ value: f.value, label: f.label }))}
                  onChange={(next) => setStatus(next as MemoryStatus | "")}
                />
                <div className="memory-kinds" role="group" aria-label="Kind">
                  <button
                    type="button"
                    className="chip"
                    aria-pressed={kind === null}
                    onClick={() => setKind(null)}
                  >
                    All
                  </button>
                  {MEMORY_KINDS.map((k) => (
                    <button
                      key={k.value}
                      type="button"
                      className="chip"
                      aria-pressed={kind === k.value}
                      onClick={() => setKind(kind === k.value ? null : k.value)}
                    >
                      {k.label}
                    </button>
                  ))}
                </div>
              </div>

              {error && (
                <p dir="auto" className="notice notice--error" role="alert">
                  {error}
                </p>
              )}
              {!data && !error && <LoadingState label="Loading memory…" />}
              {data?.items.length === 0 && (
                <EmptyState isFiltered={isFiltered} onCreate={() => setCreating(true)} />
              )}
              {data && data.items.length > 0 && (
                <ul className="memory-list">
                  {data.items.map((item) => (
                    <li key={item.id}>
                      <MemoryRow item={item} onOpen={() => setOpenId(item.id)} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <aside className="memory-side">
              <MemoryRecall key={workspace} workspace={workspace} onOpen={setOpenId} />
            </aside>
          </div>

          <MemoryDetail
            itemId={openId}
            workspace={workspace}
            items={[...(data?.items ?? []), ...waiting]}
            onClose={() => setOpenId(null)}
            onChanged={load}
          />
          <MemoryCreate
            isOpen={isCreating}
            workspace={workspace}
            onClose={() => setCreating(false)}
            onCreated={load}
          />
        </>
      )}
    </div>
  );
}

function MemoryRow({ item, onOpen }: { item: MemoryItem; onOpen: () => void }) {
  return (
    <button type="button" className="memory-row" onClick={onOpen}>
      <span dir="auto" className="memory-kind" data-kind={item.kind}>
        {KIND_LABEL[item.kind]}
      </span>
      <span className="memory-row__main">
        <span className="memory-row__title">
          <span dir="auto">{item.title}</span>
          {item.status !== "active" && (
            <span dir="auto" className="memory-status" data-status={item.status}>
              {STATUS_LABEL[item.status]}
            </span>
          )}
        </span>
        {item.body && <span dir="auto" className="memory-row__body">{item.body}</span>}
        <span className="memory-row__meta">
          <span dir="auto">{sourceLabel(item.source)}</span>
          {item.author && <span>by {item.author}</span>}
          {item.shared && <span className="tag">Shared</span>}
          <span dir="auto" title={`${Math.round(item.confidence * 100)}% confidence`}>
            {confidenceLabel(item.confidence)}
          </span>
          {item.paths.length > 0 && <span className="mono">{item.paths.join(", ")}</span>}
          <time dateTime={item.updated_at}>{relativeTime(item.updated_at)}</time>
        </span>
      </span>
    </button>
  );
}

function EmptyState({ isFiltered, onCreate }: { isFiltered: boolean; onCreate: () => void }) {
  if (isFiltered) {
    return (
      <div className="empty">
        <p className="empty__title">Nothing matches</p>
        <p className="field__hint">Try another kind or search, or clear the filters.</p>
      </div>
    );
  }
  return (
    <div className="empty">
      <BookMarked size={20} aria-hidden />
      <p className="empty__title">Nothing remembered yet</p>
      <p className="field__hint">
        Agents record decisions, mistakes and fixes here as they work. You can also add what every
        task should know, such as a decision about a folder, so agents are reminded before
        changing it.
      </p>
      <button type="button" className="btn" onClick={onCreate}>
        <Plus size={14} aria-hidden /> Add the first memory
      </button>
    </div>
  );
}
