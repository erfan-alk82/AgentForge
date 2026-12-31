import { useEffect, useId, useRef, useState } from "react";
import { useDiscardGuard } from "../hooks/useDiscardGuard";
import {
  ArrowUpCircle,
  History,
  Library,
  Pin,
  Pencil,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  UploadCloud,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import { withAcknowledgement } from "../lib/acknowledge";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { Skill, SkillInput, SkillPreview, SkillUpdate } from "../api/types";
import { Drawer } from "../components/Drawer";
import { SkillHistory } from "../components/SkillHistory";
import { MarketplacePanel, PreviewDrawer, shortRef } from "../components/SkillMarketplace";
import { SkillPublish } from "../components/SkillPublish";
import { tabProps } from "../components/ui/tabs";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";

const TABS = ["installed", "catalog"] as const;
type Tab = (typeof TABS)[number];
type Editing = { id: string | null; input: SkillInput };
const BLANK: SkillInput = { name: "", description: "", body: "" };

export function SkillsView() {
  const installed = useResource(api.listSkills);
  const agents = useResource(api.listAgents);
  const sources = useResource(api.listSkillSources);
  const [tab, setTab] = useKeptState<Tab>("skills.tab", "installed");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [preview, setPreview] = useState<SkillPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updates, setUpdates] = useState<SkillUpdate[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [history, setHistory] = useState<Skill | null>(null);
  const [publishing, setPublishing] = useState<Skill | null>(null);
  const [isLoadingPreview, setLoadingPreview] = useState(false);
  const errorRef = useRef<HTMLDivElement>(null);
  // An action far down the list reports at the top: bring the message into view.
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [error]);
  const sourceKinds = Object.fromEntries((sources.data ?? []).map((s) => [s.id, s.kind]));
  const list = installed.data ?? [];
  const sourceNames: Record<string, string> = {
    custom: "Custom",
    ...Object.fromEntries((sources.data ?? []).map((s) => [s.id, s.name])),
  };
  const sourceName = (id: string) => sourceNames[id] ?? id;

  const checkUpdates = async () => {
    setBusy("check");
    setError(null);
    try {
      setUpdates(await api.skillUpdates());
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const applyUpdate = async (skill: Skill) => {
    setBusy(skill.id);
    setError(null);
    try {
      const saved = await withAcknowledgement("Update anyway", (acknowledged) =>
        api.updateSkillFromSource(skill.id, acknowledged),
      );
      if (saved === null) return;
      setUpdates((current) => current?.filter((u) => u.skill_id !== skill.id) ?? null);
      await installed.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const usedBy = (skill: Skill) =>
    (agents.data ?? []).filter((a) => a.skills.includes(skill.id)).map((a) => a.name);

  const remove = async (skill: Skill) => {
    const users = usedBy(skill);
    const confirmed = await confirmAction({
      message:
        `Remove the skill “${skill.name}”?` +
        (users.length ? ` It is a default skill of ${users.join(", ")}.` : ""),
      confirmLabel: "Remove skill",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await api.deleteSkill(skill.id);
      toast("Skill removed");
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
            Reusable know-how for agents. Install it from{" "}
            <a href="https://ecc.tools" target="_blank" rel="noopener noreferrer">
              ECC
            </a>
            , GitHub repositories, folders or registries, or write your own. Attach them to a task
            or give them to an agent by default.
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
        <button className="tabs__tab" {...tabProps(TABS, "installed", tab, setTab)}>
          <Sparkles size={15} aria-hidden /> Installed {installed.data && <span className="count">{list.length}</span>}
        </button>
        <button className="tabs__tab" {...tabProps(TABS, "catalog", tab, setTab)}>
          <Library size={15} aria-hidden /> Marketplace
        </button>
      </div>

      {error && (
        <div className="notice notice--error" role="alert" ref={errorRef}>
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}

      {tab === "installed" && (
        <div role="tabpanel" id="panel-installed" aria-labelledby="tab-installed">
          {installed.loading && !installed.data && <LoadingState label="Loading skills…" />}
          {installed.error && !installed.data && (
            <LoadError message={installed.error} onRetry={installed.reload} />
          )}
          {installed.data && list.length === 0 && (
            <div className="empty">
              <h2 className="empty__title">No skills yet</h2>
              <p>Browse the marketplace for ready-made skills such as TDD or code review.</p>
              <button type="button" className="btn" onClick={() => setTab("catalog")}>
                <Library size={16} aria-hidden /> Browse skills
              </button>
            </div>
          )}
          {list.some((s) => s.source !== "custom") && (
            <div className="skill-updates">
              <button
                type="button"
                className="btn btn--ghost"
                onClick={() => void checkUpdates()}
                disabled={busy !== null}
              >
                <RefreshCw size={15} aria-hidden className={busy === "check" ? "spin" : undefined} />
                Check for updates
              </button>
              {updates && (
                <span className="field__hint" role="status">
                  {updates.length === 0
                    ? "Everything is up to date."
                    : `Updates available: ${updates.length}.`}
                </span>
              )}
            </div>
          )}
          <ul className="skill-list">
            {list.map((skill) => {
              const users = usedBy(skill);
              const update = updates?.find((u) => u.skill_id === skill.id);
              const version = shortRef(skill.source_ref);
              return (
                <li key={skill.id} className="skill-row">
                  <div className="skill-row__main">
                    <div className="skill-row__name">
                      <Sparkles size={14} aria-hidden />
                      <span dir="auto" className="skill-row__title">{skill.name}</span>
                      <span dir="auto" className={skill.source === "custom" ? "tag" : "tag tag--accent"}>
                        {sourceName(skill.source)}
                      </span>
                      {skill.pinned && (
                        <span className="tag" title="Pinned: update checks skip it">
                          <Pin size={11} aria-hidden /> Pinned
                        </span>
                      )}
                      {update && <span className="tag tag--update">Update available</span>}
                    </div>
                    <p dir="auto" className="skill-row__desc">{skill.description}</p>
                    <p className="field__hint">
                      {users.length ? `Default for ${users.join(", ")}` : "Not on any agent"}
                      {skill.license && ` · ${skill.license}`}
                      {version && ` · ${version}`}
                      {skill.source_url?.startsWith("http") && (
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
                    {update && (
                      <button
                        type="button"
                        className="btn"
                        disabled={busy !== null}
                        onClick={() => void applyUpdate(skill)}
                      >
                        <ArrowUpCircle size={15} aria-hidden />
                        {busy === skill.id ? "Updating…" : "Update"}
                      </button>
                    )}
                    {skill.source === "custom" && (
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Publish ${skill.name} to GitHub`}
                        title="Publish to GitHub"
                        onClick={() => setPublishing(skill)}
                      >
                        <UploadCloud size={16} aria-hidden />
                      </button>
                    )}
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`History of ${skill.name}`}
                      title="History and rollback"
                      onClick={() => setHistory(skill)}
                    >
                      <History size={16} aria-hidden />
                    </button>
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

      {isLoadingPreview && (
        <p className="working" role="status">
          Loading the preview…
        </p>
      )}

      {tab === "catalog" && (
        <MarketplacePanel
          installed={list}
          onPreview={async (skill) => {
            setError(null);
            setLoadingPreview(true);
            try {
              setPreview(await api.previewSkill(skill.name, skill.source));
            } catch (err) {
              setError(errorMessage(err));
            } finally {
              setLoadingPreview(false);
            }
          }}
        />
      )}

      <PreviewDrawer
        preview={preview}
        sourceName={preview ? sourceName(preview.source) : ""}
        canPin={preview ? sourceKinds[preview.source] === "github" : false}
        onClose={() => setPreview(null)}
        onInstalled={async () => {
          await installed.reload();
          setPreview((p) => (p ? { ...p, installed: true } : p));
        }}
      />
      <SkillHistory
        skill={history}
        sourceName={sourceName}
        onClose={() => setHistory(null)}
        onRestored={async () => {
          setUpdates(null);
          await installed.reload();
        }}
      />
      <SkillPublish skill={publishing} onClose={() => setPublishing(null)} />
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
  const [isChecked, setChecked] = useState(false);
  const isDirty =
    editing !== null && JSON.stringify(draft) !== JSON.stringify(editing.input);
  const close = useDiscardGuard(isDirty, onClose, isSaving);
  const missing = (field: keyof SkillInput) => isChecked && !draft[field].trim();

  // Reset the form whenever a different skill is opened (state derived from props).
  if (editing !== opened) {
    setOpened(editing);
    setDraft(editing?.input ?? BLANK);
    setError(null);
    setChecked(false);
  }

  const save = async () => {
    if (!editing) return;
    setChecked(true);
    const first = (["name", "description", "body"] as const).find((field) => !draft[field].trim());
    if (first) {
      document.getElementById(`${id}-${first === "description" ? "desc" : first}`)?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const saved = await withAcknowledgement("Save anyway", (acknowledged) =>
        editing.id
          ? api.updateSkill(editing.id, draft, acknowledged)
          : api.createSkill(draft, acknowledged),
      );
      if (saved !== null) await onSaved();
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
      onClose={() => void close()}
      onSubmit={() => void save()}
      size="lg"
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={() => void close()}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving}>
            {isSaving ? "Saving…" : "Save skill"}
          </button>
        </>
      }
    >
      {error && (
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {editing?.id && (
        <p className="field__hint">
          Saving an installed skill makes it your own copy; it stops getting updates.
        </p>
      )}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-name`}>
          Name
        </label>
        <input
          id={`${id}-name`}
          className="input"
          value={draft.name}
          aria-invalid={missing("name")}
          aria-describedby={missing("name") ? `${id}-name-error` : undefined}
          maxLength={80}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
        {missing("name") && (
          <span className="field__error" id={`${id}-name-error`}>
            Give the skill a name.
          </span>
        )}
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-desc`}>
          When to use it
        </label>
        <input
          id={`${id}-desc`}
          className="input"
          value={draft.description}
          aria-invalid={missing("description")}
          aria-describedby={missing("description") ? `${id}-desc-error` : undefined}
          maxLength={500}
          placeholder="One line. Agents read this to decide whether the skill fits."
          onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        />
        {missing("description") && (
          <span className="field__error" id={`${id}-desc-error`}>
            Say in one line when to use it.
          </span>
        )}
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-body`}>
          Guidance (Markdown)
        </label>
        <textarea
          id={`${id}-body`}
          className="textarea skill-body__input"
          value={draft.body}
          aria-invalid={missing("body")}
          aria-describedby={missing("body") ? `${id}-body-error` : undefined}
          maxLength={100_000}
          onChange={(e) => setDraft({ ...draft, body: e.target.value })}
        />
        {missing("body") && (
          <span className="field__error" id={`${id}-body-error`}>
            Write the guidance.
          </span>
        )}
      </div>
    </Drawer>
  );
}
