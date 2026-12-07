import { useId, useMemo, useRef, useState } from "react";
import {
  Check,
  Download,
  ExternalLink,
  Library,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Skill, SkillInput, SkillPreview } from "../api/types";
import { Drawer } from "../components/Drawer";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";

type Tab = "installed" | "catalog";
type Editing = { id: string | null; input: SkillInput };
const BLANK: SkillInput = { name: "", description: "", body: "" };
const CATALOG_PAGE = 60;

export function SkillsView() {
  const installed = useResource(api.listSkills);
  const agents = useResource(api.listAgents);
  const [tab, setTab] = useKeptState<Tab>("skills.tab", "installed");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [preview, setPreview] = useState<SkillPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = installed.data ?? [];

  const usedBy = (skill: Skill) =>
    (agents.data ?? []).filter((a) => a.skills.includes(skill.id)).map((a) => a.name);

  const remove = async (skill: Skill) => {
    if (!window.confirm(`Remove the skill “${skill.name}”?`)) return;
    setError(null);
    try {
      await api.deleteSkill(skill.id);
      await installed.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">Skills</h1>
          <p className="page__lede">
            Reusable know-how for agents. Add skills from{" "}
            <a href="https://ecc.tools" target="_blank" rel="noopener noreferrer">
              ECC
            </a>{" "}
            or write your own, then attach them to a task or give them to an agent by default.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => setEditing({ id: null, input: { ...BLANK } })}
        >
          <Plus size={16} aria-hidden /> New skill
        </button>
      </header>

      <div className="tabs" role="tablist" aria-label="Skills">
        <button
          type="button"
          role="tab"
          id="tab-installed"
          aria-selected={tab === "installed"}
          aria-controls="panel-installed"
          className="tabs__tab"
          onClick={() => setTab("installed")}
        >
          <Sparkles size={15} aria-hidden /> Installed <span className="count">{list.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          id="tab-catalog"
          aria-selected={tab === "catalog"}
          aria-controls="panel-catalog"
          className="tabs__tab"
          onClick={() => setTab("catalog")}
        >
          <Library size={15} aria-hidden /> ECC catalogue
        </button>
      </div>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}

      {tab === "installed" && (
        <div role="tabpanel" id="panel-installed" aria-labelledby="tab-installed">
          {installed.loading && !installed.data && <p className="working">Loading skills…</p>}
          {installed.error && !installed.data && (
            <div className="notice notice--error" role="alert">
              <XCircle size={16} aria-hidden /> {installed.error}
            </div>
          )}
          {installed.data && list.length === 0 && (
            <div className="empty">
              <h2 className="empty__title">No skills yet</h2>
              <p>Browse the ECC catalogue for ready-made skills such as TDD or code review.</p>
              <button type="button" className="btn btn--primary" onClick={() => setTab("catalog")}>
                <Library size={16} aria-hidden /> Browse ECC skills
              </button>
            </div>
          )}
          <ul className="skill-list">
            {list.map((skill) => {
              const users = usedBy(skill);
              return (
                <li key={skill.id} className="skill-row">
                  <div className="skill-row__main">
                    <div className="skill-row__name">
                      <Sparkles size={14} aria-hidden /> {skill.name}
                      <span className={skill.source === "ecc" ? "tag tag--accent" : "tag"}>
                        {skill.source === "ecc" ? "ECC" : "Custom"}
                      </span>
                    </div>
                    <p className="skill-row__desc">{skill.description}</p>
                    <p className="field__hint">
                      {users.length ? `Default for ${users.join(", ")}` : "Not on any agent"}
                      {skill.source_url && (
                        <>
                          {" · "}
                          <a href={skill.source_url} target="_blank" rel="noopener noreferrer">
                            Source
                          </a>
                        </>
                      )}
                    </p>
                  </div>
                  <div className="provider-row__actions">
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Edit ${skill.name}`}
                      onClick={() =>
                        setEditing({
                          id: skill.id,
                          input: {
                            name: skill.name,
                            description: skill.description,
                            body: skill.body,
                          },
                        })
                      }
                    >
                      <Pencil size={16} aria-hidden />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Remove ${skill.name}`}
                      onClick={() => void remove(skill)}
                    >
                      <Trash2 size={16} aria-hidden />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {tab === "catalog" && (
        <CatalogPanel
          onPreview={async (name) => {
            setError(null);
            try {
              setPreview(await api.previewSkill(name));
            } catch (err) {
              setError(errorMessage(err));
            }
          }}
        />
      )}

      <PreviewDrawer
        preview={preview}
        onClose={() => setPreview(null)}
        onInstalled={async () => {
          await installed.reload();
          setPreview((p) => (p ? { ...p, installed: true } : p));
        }}
      />
      <SkillEditor
        editing={editing}
        onClose={() => setEditing(null)}
        onSaved={async () => {
          setEditing(null);
          await installed.reload();
        }}
      />
    </div>
  );
}

function CatalogPanel({ onPreview }: { onPreview: (name: string) => Promise<void> }) {
  const force = useRef(false);
  const catalog = useResource(() => api.skillCatalog(force.current));
  const [isRefreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useKeptState("skills.query", "");
  const [limit, setLimit] = useState(CATALOG_PAGE);
  const [opening, setOpening] = useState<string | null>(null);
  const needle = query.trim().toLowerCase();
  const matches = useMemo(
    () => (catalog.data?.skills ?? []).filter((s) => s.name.includes(needle)),
    [catalog.data, needle],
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
        <button
          type="button"
          className="btn btn--ghost"
          onClick={() => void refresh()}
          disabled={isRefreshing}
        >
          <RefreshCw size={15} aria-hidden className={isRefreshing ? "spin" : undefined} /> Refresh
        </button>
      </div>
      {catalog.loading && !catalog.data && <p className="working">Loading the ECC catalogue…</p>}
      {catalog.error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {catalog.error}
        </div>
      )}
      {catalog.data && (
        <>
          <p className="field__hint" role="status">
            {matches.length} of {catalog.data.skills.length} skills from{" "}
            <a href={catalog.data.url} target="_blank" rel="noopener noreferrer">
              {catalog.data.repo}
            </a>{" "}
            (MIT licence). Open one to read it before installing.
          </p>
          {matches.length === 0 ? (
            <p className="sidebar__empty">No skills match “{query}”.</p>
          ) : (
            <ul className="catalog-grid">
              {matches.slice(0, limit).map((skill) => (
                <li key={skill.name}>
                  <button
                    type="button"
                    className="catalog-item"
                    disabled={opening !== null}
                    onClick={async () => {
                      setOpening(skill.name);
                      await onPreview(skill.name);
                      setOpening(null);
                    }}
                  >
                    <span className="catalog-item__name">{skill.name}</span>
                    {skill.installed ? (
                      <span className="tag tag--accent">
                        <Check size={11} aria-hidden /> Installed
                      </span>
                    ) : opening === skill.name ? (
                      <span className="field__hint">Opening…</span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {matches.length > limit && (
            <button type="button" className="btn" onClick={() => setLimit((n) => n + CATALOG_PAGE)}>
              Show more ({matches.length - limit} left)
            </button>
          )}
        </>
      )}
    </div>
  );
}

function PreviewDrawer({
  preview,
  onClose,
  onInstalled,
}: {
  preview: SkillPreview | null;
  onClose: () => void;
  onInstalled: () => Promise<void>;
}) {
  const [isInstalling, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const install = async () => {
    if (!preview) return;
    setInstalling(true);
    setError(null);
    try {
      await api.installSkill(preview.name);
      await onInstalled();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setInstalling(false);
    }
  };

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
            <a
              className="btn btn--ghost drawer__foot-start"
              href={preview.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              <ExternalLink size={15} aria-hidden /> View on GitHub
            </a>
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
      {preview && <pre className="skill-body">{preview.body}</pre>}
    </Drawer>
  );
}

function SkillEditor({
  editing,
  onClose,
  onSaved,
}: {
  editing: Editing | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const id = useId();
  const [draft, setDraft] = useState<SkillInput>(BLANK);
  const [opened, setOpened] = useState<Editing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  // Reset the form whenever a different skill is opened (state derived from props).
  if (editing !== opened) {
    setOpened(editing);
    setDraft(editing?.input ?? BLANK);
    setError(null);
  }

  const save = async () => {
    if (!editing) return;
    if (!draft.name.trim() || !draft.description.trim() || !draft.body.trim()) {
      setError("Fill in the name, a one-line description and the guidance.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (editing.id) await api.updateSkill(editing.id, draft);
      else await api.createSkill(draft);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Drawer
      isOpen={editing !== null}
      title={editing?.id ? `Edit ${editing.input.name}` : "New skill"}
      description="Write it like instructions for a capable colleague."
      onClose={onClose}
      onSubmit={() => void save()}
      size="lg"
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving}>
            {isSaving ? "Saving…" : "Save skill"}
          </button>
        </>
      }
    >
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {editing?.id && (
        <p className="field__hint">Saving a catalogue skill makes it your own custom copy.</p>
      )}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-name`}>
          Name
        </label>
        <input
          id={`${id}-name`}
          className="input"
          value={draft.name}
          maxLength={80}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-desc`}>
          When to use it
        </label>
        <input
          id={`${id}-desc`}
          className="input"
          value={draft.description}
          maxLength={500}
          placeholder="One line. Agents read this to decide whether the skill fits."
          onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-body`}>
          Guidance (Markdown)
        </label>
        <textarea
          id={`${id}-body`}
          className="textarea skill-body__input"
          value={draft.body}
          maxLength={100_000}
          onChange={(e) => setDraft({ ...draft, body: e.target.value })}
        />
      </div>
    </Drawer>
  );
}
