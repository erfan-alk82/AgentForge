import { useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Download,
  ExternalLink,
  RefreshCw,
  Search,
  Settings2,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { CatalogSkill, SkillPreview } from "../api/types";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";
import { Drawer } from "./Drawer";
import { SkillSources } from "./SkillSources";

const CATALOG_PAGE = 60;
const ALL = "all";

/** Every word must appear in the name, description, author or tags. */
export function matchesQuery(skill: CatalogSkill, query: string): boolean {
  const haystack = [skill.name, skill.description, skill.author ?? "", ...skill.tags]
    .join(" ")
    .toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}

export function shortRef(ref: string | null): string | null {
  if (!ref) return null;
  return /^[0-9a-f]{40}$/.test(ref) ? ref.slice(0, 7) : ref;
}

type PanelProps = {
  onPreview: (skill: CatalogSkill) => Promise<void>;
};

/** Skills from every source: search, filter by source, open one to read it first. */
export function MarketplacePanel({ onPreview }: PanelProps) {
  const force = useRef(false);
  const catalog = useResource(() => api.skillCatalog(force.current));
  const [isRefreshing, setRefreshing] = useState(false);
  const [isManaging, setManaging] = useState(false);
  const [query, setQuery] = useKeptState("skills.query", "");
  const [sourceFilter, setSourceFilter] = useKeptState("skills.source", ALL);
  const [limit, setLimit] = useState(CATALOG_PAGE);
  const [opening, setOpening] = useState<string | null>(null);
  const sources = catalog.data?.sources ?? [];
  const names = Object.fromEntries(sources.map((s) => [s.id, s.name]));
  const failing = sources.filter((s) => s.error);
  const matches = useMemo(
    () =>
      (catalog.data?.skills ?? []).filter(
        (s) => (sourceFilter === ALL || s.source === sourceFilter) && matchesQuery(s, query),
      ),
    [catalog.data, query, sourceFilter],
  );

  const refresh = async () => {
    force.current = true;
    setRefreshing(true);
    await catalog.reload();
    force.current = false;
    setRefreshing(false);
  };

  return (
    <div role="tabpanel" id="panel-catalog" aria-labelledby="tab-catalog" className="stack">
      <div className="catalog-bar">
        <div className="search-field">
          <Search size={15} aria-hidden />
          <label className="visually-hidden" htmlFor="catalog-search">
            Search skills
          </label>
          <input
            id="catalog-search"
            type="search"
            className="input"
            placeholder="Search, e.g. tdd, review, python…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(CATALOG_PAGE);
            }}
          />
        </div>
        <label className="visually-hidden" htmlFor="catalog-source">
          Source
        </label>
        <select
          id="catalog-source"
          className="input select catalog-bar__source"
          value={sources.some((s) => s.id === sourceFilter) ? sourceFilter : ALL}
          onChange={(e) => {
            setSourceFilter(e.target.value);
            setLimit(CATALOG_PAGE);
          }}
        >
          <option value={ALL}>All sources</option>
          {sources.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({s.count ?? 0})
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn btn--ghost"
          onClick={() => void refresh()}
          disabled={isRefreshing}
        >
          <RefreshCw size={15} aria-hidden className={isRefreshing ? "spin" : undefined} /> Refresh
        </button>
        <button type="button" className="btn" onClick={() => setManaging(true)}>
          <Settings2 size={15} aria-hidden /> Sources
        </button>
      </div>

      {catalog.loading && !catalog.data && <p className="working">Loading skills…</p>}
      {catalog.error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {catalog.error}
        </div>
      )}
      {failing.map((s) => (
        <p key={s.id} className="perm__warning" role="note">
          <AlertTriangle size={14} aria-hidden /> {s.name}: {s.error}
        </p>
      ))}

      {catalog.data && (
        <>
          <p className="field__hint" role="status">
            {matches.length} of {catalog.data.skills.length} skills from {sources.length}{" "}
            {sources.length === 1 ? "source" : "sources"}. Open one to read it, with its source,
            licence and any warnings, before installing.
          </p>
          {matches.length === 0 ? (
            <p className="sidebar__empty">No skills match your search.</p>
          ) : (
            <ul className="catalog-grid">
              {matches.slice(0, limit).map((skill) => {
                const key = `${skill.source}/${skill.name}`;
                return (
                  <li key={key}>
                    <button
                      type="button"
                      className="catalog-item"
                      disabled={opening !== null}
                      onClick={async () => {
                        setOpening(key);
                        await onPreview(skill);
                        setOpening(null);
                      }}
                    >
                      <span className="catalog-item__name">{skill.name}</span>
                      {skill.description && (
                        <span className="catalog-item__desc">{skill.description}</span>
                      )}
                      <span className="catalog-item__meta">
                        <span className="tag">{names[skill.source] ?? skill.source}</span>
                        {skill.installed && (
                          <span className="tag tag--accent">
                            <Check size={11} aria-hidden /> Installed
                          </span>
                        )}
                        {opening === key && <span className="field__hint">Opening…</span>}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {matches.length > limit && (
            <button type="button" className="btn" onClick={() => setLimit((n) => n + CATALOG_PAGE)}>
              Show more ({matches.length - limit} left)
            </button>
          )}
        </>
      )}

      <SkillSources
        isOpen={isManaging}
        sources={sources}
        onClose={() => setManaging(false)}
        onChanged={refresh}
      />
    </div>
  );
}

type PreviewProps = {
  preview: SkillPreview | null;
  sourceName: string;
  onClose: () => void;
  onInstalled: () => Promise<void>;
};

/** Read a skill, with where it comes from and what to watch for, before installing. */
export function PreviewDrawer({ preview, sourceName, onClose, onInstalled }: PreviewProps) {
  const [isInstalling, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const install = async () => {
    if (!preview) return;
    setInstalling(true);
    setError(null);
    try {
      await api.installSkill(preview.name, preview.source);
      await onInstalled();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setInstalling(false);
    }
  };

  const isWeb = preview?.url.startsWith("http") ?? false;
  return (
    <Drawer
      isOpen={preview !== null}
      title={preview?.name ?? "Skill"}
      description={preview?.description}
      onClose={onClose}
      size="lg"
      footer={
        preview && (
          <>
            {isWeb && (
              <a
                className="btn btn--ghost drawer__foot-start"
                href={preview.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ExternalLink size={15} aria-hidden /> View source
              </a>
            )}
            <button type="button" className="btn btn--ghost" onClick={onClose}>
              Close
            </button>
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => void install()}
              disabled={preview.installed || isInstalling}
            >
              {preview.installed ? (
                <>
                  <Check size={15} aria-hidden /> Installed
                </>
              ) : (
                <>
                  <Download size={15} aria-hidden /> {isInstalling ? "Installing…" : "Install"}
                </>
              )}
            </button>
          </>
        )
      }
    >
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {preview && (
        <>
          <dl className="skill-meta">
            <div>
              <dt>Source</dt>
              <dd>{sourceName}</dd>
            </div>
            <div>
              <dt>Author</dt>
              <dd>{preview.author ?? "Unknown"}</dd>
            </div>
            <div>
              <dt>Licence</dt>
              <dd>{preview.license ?? "Not stated"}</dd>
            </div>
            {preview.ref && (
              <div>
                <dt>Version</dt>
                <dd className="mono">{shortRef(preview.ref)}</dd>
              </div>
            )}
          </dl>
          {preview.warnings.length > 0 && (
            <div className="perm__warning skill-warnings" role="note">
              <AlertTriangle size={14} aria-hidden />
              <ul>
                {preview.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          )}
          <pre className="skill-body">{preview.body}</pre>
        </>
      )}
    </Drawer>
  );
}
