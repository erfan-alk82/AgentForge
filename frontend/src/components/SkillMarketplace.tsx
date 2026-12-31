import { useId, useMemo, useRef, useState } from "react";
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
import { ClearButton } from "./ui/ClearButton";
import { Select } from "./ui/Select";
import type { CatalogSkill, Skill, SkillPreview } from "../api/types";
import { useResource } from "../hooks/useResource";
import { withAcknowledgement } from "../lib/acknowledge";
import { useKeptState } from "../lib/persist";
import { Drawer } from "./Drawer";
import { SkillFindings } from "./SkillFindings";
import { SkillSources } from "./SkillSources";

const CATALOG_PAGE = 60;
const ALL = "all";
const GIT_REF = /^[A-Za-z0-9._/-]{1,100}$/;

export type CatalogSort = "name" | "updated" | "popularity";
const SORTS: { value: CatalogSort; label: string }[] = [
  { value: "name", label: "Name" },
  { value: "updated", label: "Recently updated" },
  { value: "popularity", label: "Most popular" },
];

/** By name, or newest / most popular first; skills without that data follow, by name. */
export function sortSkills(skills: CatalogSkill[], sort: CatalogSort): CatalogSkill[] {
  const byName = [...skills].sort(
    (a, b) => a.name.localeCompare(b.name) || a.source.localeCompare(b.source),
  );
  if (sort === "name") return byName;
  const value = (s: CatalogSkill) => (sort === "updated" ? s.updated_at : s.popularity);
  const known = byName.filter((s) => value(s) !== null);
  known.sort((a, b) => {
    const [x, y] = [value(a) ?? "", value(b) ?? ""];
    return x === y ? 0 : x < y ? 1 : -1;
  });
  return [...known, ...byName.filter((s) => value(s) === null)];
}

export function checkRef(ref: string): string | null {
  const value = ref.trim();
  if (!value) return null;
  return GIT_REF.test(value) && !value.includes("..")
    ? null
    : "Use a tag, branch or commit name (letters, digits, . _ / -).";
}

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
  /** Installed skills, so cards stay right after installs without reloading the catalogue. */
  installed: Skill[];
  onPreview: (skill: CatalogSkill) => Promise<void>;
};

/** Skills from every source: search, filter by source, open one to read it first. */
export function MarketplacePanel({ installed, onPreview }: PanelProps) {
  const installedKeys = new Set(installed.map((s) => `${s.source}/${s.id}`));
  const force = useRef(false);
  const catalog = useResource(() => api.skillCatalog(force.current));
  const [isRefreshing, setRefreshing] = useState(false);
  const [isManaging, setManaging] = useState(false);
  const [query, setQuery] = useKeptState("skills.query", "");
  const [sourceFilter, setSourceFilter] = useKeptState("skills.source", ALL);
  const [tagFilter, setTagFilter] = useKeptState("skills.tag", ALL);
  const [sort, setSort] = useKeptState<CatalogSort>("skills.sort", "name");
  const [limit, setLimit] = useState(CATALOG_PAGE);
  const [opening, setOpening] = useState<string | null>(null);
  const sources = catalog.data?.sources ?? [];
  const names = Object.fromEntries(sources.map((s) => [s.id, s.name]));
  const failing = sources.filter((s) => s.error);
  const tags = useMemo(
    () => [...new Set((catalog.data?.skills ?? []).flatMap((s) => s.tags))].sort(),
    [catalog.data],
  );
  const activeTag = tags.includes(tagFilter) ? tagFilter : ALL;
  const matches = useMemo(
    () =>
      sortSkills(
        (catalog.data?.skills ?? []).filter(
          (s) =>
            (sourceFilter === ALL || s.source === sourceFilter) &&
            (activeTag === ALL || s.tags.includes(activeTag)) &&
            matchesQuery(s, query),
        ),
        sort,
      ),
    [catalog.data, query, sourceFilter, activeTag, sort],
  );
  const hasRanking = (catalog.data?.skills ?? []).some(
    (s) => s.updated_at !== null || s.popularity !== null,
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
          <ClearButton
            value={query}
            onClear={() => {
              setQuery("");
              setLimit(CATALOG_PAGE);
            }}
          />
        </div>
        <label className="visually-hidden" htmlFor="catalog-source">
          Source
        </label>
        <Select
          id="catalog-source"
          className="catalog-bar__source"
          value={sources.some((s) => s.id === sourceFilter) ? sourceFilter : ALL}
          options={[
            { value: ALL, label: "All sources" },
            ...sources.map((s) => ({ value: s.id, label: `${s.name} (${s.count ?? 0})` })),
          ]}
          onChange={(next) => {
            setSourceFilter(next);
            setLimit(CATALOG_PAGE);
          }}
        />
        {tags.length > 0 && (
          <>
            <label className="visually-hidden" htmlFor="catalog-tag">
              Tag
            </label>
            <Select
              id="catalog-tag"
              className="catalog-bar__source"
              value={activeTag}
              options={[
                { value: ALL, label: "All tags" },
                ...tags.map((t) => ({ value: t, label: t })),
              ]}
              onChange={(next) => {
                setTagFilter(next);
                setLimit(CATALOG_PAGE);
              }}
            />
          </>
        )}
        <label className="visually-hidden" htmlFor="catalog-sort">
          Sort by
        </label>
        <Select
          id="catalog-sort"
          className="catalog-bar__source"
          value={sort}
          options={SORTS.map((o) => ({ value: o.value, label: `Sort: ${o.label}` }))}
          onChange={(next) => setSort(next as CatalogSort)}
        />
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
            {sort !== "name" &&
              (hasRanking
                ? " Only registries report dates and popularity; other skills follow by name."
                : " None of your sources report dates or popularity, so skills are listed by name.")}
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
                      <span dir="auto" className="catalog-item__name">{skill.name}</span>
                      {skill.description && (
                        <span dir="auto" className="catalog-item__desc">{skill.description}</span>
                      )}
                      <span className="catalog-item__meta">
                        <span dir="auto" className="tag">{names[skill.source] ?? skill.source}</span>
                        {skill.tags.slice(0, 2).map((t) => (
                          <span key={t} className="tag tag--topic">
                            {t}
                          </span>
                        ))}
                        {installedKeys.has(key) && (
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
  /** GitHub sources can be pinned to a tag or commit. */
  canPin: boolean;
  onClose: () => void;
  onInstalled: () => Promise<void>;
};

/** Read a skill, with where it comes from and what to watch for, before installing. */
export function PreviewDrawer({
  preview,
  sourceName,
  canPin,
  onClose,
  onInstalled,
}: PreviewProps) {
  const id = useId();
  const [isInstalling, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pin, setPin] = useState("");
  const [shown, setShown] = useState<SkillPreview | null>(null);
  // A different skill opened: start with no pin and no error (state derived from props).
  if (preview?.name !== shown?.name || preview?.source !== shown?.source) {
    setShown(preview);
    setPin("");
    setError(null);
  }
  const pinError = checkRef(pin);
  const ref = pin.trim();

  const install = async () => {
    if (!preview || pinError) return;
    setInstalling(true);
    setError(null);
    try {
      const saved = await withAcknowledgement("Install anyway", (acknowledged) =>
        api.installSkill(preview.name, preview.source, ref || undefined, acknowledged),
      );
      if (saved === null) return;
      setPin("");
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
              disabled={(preview.installed && !ref) || isInstalling || pinError !== null}
            >
              {ref ? (
                <>
                  <Download size={15} aria-hidden /> {isInstalling ? "Installing…" : `Install ${ref}`}
                </>
              ) : preview.installed ? (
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
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {preview && (
        <>
          <dl className="skill-meta">
            <div>
              <dt>Source</dt>
              <dd dir="auto">{sourceName}</dd>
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
          {canPin && (
            <div className="field">
              <label className="field__label" htmlFor={`${id}-pin`}>
                Pin to a version <span className="field__hint">· optional</span>
              </label>
              <input
                id={`${id}-pin`}
                className="input mono"
                value={pin}
                maxLength={100}
                placeholder="Tag or commit, e.g. v1.2.0"
                aria-invalid={pinError !== null}
                aria-describedby={`${id}-pin-hint`}
                onChange={(e) => setPin(e.target.value)}
              />
              <p dir="auto" id={`${id}-pin-hint`} className={pinError ? "field__error" : "field__hint"}>
                {pinError ??
                  "Empty installs the latest and offers updates. A pinned skill stays at that version until you update it."}
              </p>
            </div>
          )}
          {preview.findings.length > 0 && (
            <div className="perm__warning" role="note">
              <AlertTriangle size={14} aria-hidden />
              <SkillFindings findings={preview.findings} />
            </div>
          )}
          <pre className="skill-body">{preview.body}</pre>
        </>
      )}
    </Drawer>
  );
}
