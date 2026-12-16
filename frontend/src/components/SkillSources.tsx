import { useId, useState } from "react";
import { AlertTriangle, FolderOpen, GitBranch, Globe, Plus, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { SkillSource, SkillSourceInput, SkillSourceKind } from "../api/types";
import { Drawer } from "./Drawer";

export const KINDS: Record<
  SkillSourceKind,
  { label: string; placeholder: string; hint: string; Icon: typeof Globe }
> = {
  github: {
    label: "GitHub repository",
    placeholder: "owner/repository",
    hint: "A repository with <folder>/<name>/SKILL.md. Installs are pinned to a commit.",
    Icon: GitBranch,
  },
  folder: {
    label: "Local folder",
    placeholder: "D:\\skills",
    hint: "A folder with <name>/SKILL.md (or skills/<name>/SKILL.md).",
    Icon: FolderOpen,
  },
  registry: {
    label: "Registry index (JSON)",
    placeholder: "https://example.com/skills.json",
    hint: 'A JSON file: {"skills": [{"name", "url", "description", "author", "license", "tags"}]}.',
    Icon: Globe,
  },
};

/** Checks a new source before it is sent; returns the problem or null. */
export function validateSource(input: SkillSourceInput): string | null {
  if (!input.name.trim()) return "Give the source a name.";
  const location = input.location.trim();
  if (!location) return "Enter where the skills are.";
  const repo = location.replace(/^https:\/\/github\.com\//, "").replace(/\/$/, "");
  if (input.kind === "github" && !/^[\w.-]+\/[\w.-]+$/.test(repo)) {
    return "Use the owner/repository form, e.g. affaan-m/ECC.";
  }
  if (input.kind === "registry" && !/^https?:\/\//.test(location)) {
    return "A registry is an http(s) URL to a JSON file.";
  }
  return null;
}

type Props = {
  isOpen: boolean;
  sources: SkillSource[];
  onClose: () => void;
  onChanged: () => Promise<void>;
};

/** Add and remove the places skills are installed from. ECC is built in. */
export function SkillSources({ isOpen, sources, onClose, onChanged }: Props) {
  const id = useId();
  const [kind, setKind] = useState<SkillSourceKind>("github");
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [ref, setRef] = useState("main");
  const [path, setPath] = useState("skills");
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);
  const spec = KINDS[kind];

  const add = async () => {
    const input: SkillSourceInput = { name, kind, location, ref, path };
    const problem = validateSource(input);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.addSkillSource(input);
      setName("");
      setLocation("");
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (source: SkillSource) => {
    const note = "Installed skills from it stay, but stop getting updates.";
    const confirmed = await confirmAction({
      message: `Remove the source “${source.name}”? ${note}`,
      confirmLabel: "Remove source",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await api.removeSkillSource(source.id);
      toast("Skill source removed");
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      title="Skill sources"
      description="Where the marketplace finds skills. Skill text is only read, never run."
      onSubmit={() => void add()}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Done
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving}>
            <Plus size={15} aria-hidden /> {isSaving ? "Checking…" : "Add source"}
          </button>
        </>
      }
    >
      <ul className="source-list" aria-label="Sources">
        {sources.map((source) => {
          const { Icon, label } = KINDS[source.kind];
          return (
            <li key={source.id} className="source-row">
              <Icon size={16} aria-hidden />
              <div className="source-row__text">
                <span className="source-row__name">
                  {source.name}
                  {source.builtin && <span className="tag">Built in</span>}
                </span>
                <span className="field__hint mono">
                  {label} · {source.location}
                  {source.kind === "github" && ` @ ${source.ref}`}
                </span>
                {source.error && (
                  <span className="source-row__error">
                    <AlertTriangle size={12} aria-hidden /> {source.error}
                  </span>
                )}
              </div>
              {!source.builtin && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${source.name}`}
                  onClick={() => void remove(source)}
                >
                  <Trash2 size={16} aria-hidden />
                </button>
              )}
            </li>
          );
        })}
      </ul>

      <fieldset className="form-section">
        <legend className="form-section__title">Add a source</legend>
        {error && (
          <div className="notice notice--error" role="alert">
            <XCircle size={16} aria-hidden /> {error}
          </div>
        )}
        <div className="field">
          <label className="field__label" htmlFor={`${id}-kind`}>
            Kind
          </label>
          <select
            id={`${id}-kind`}
            className="input select"
            value={kind}
            onChange={(e) => setKind(e.target.value as SkillSourceKind)}
          >
            {(Object.keys(KINDS) as SkillSourceKind[]).map((k) => (
              <option key={k} value={k}>
                {KINDS[k].label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-name`}>
            Name
          </label>
          <input
            id={`${id}-name`}
            className="input"
            value={name}
            maxLength={80}
            placeholder="Team skills"
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-location`}>
            {kind === "github" ? "Repository" : kind === "folder" ? "Folder" : "Index URL"}
          </label>
          <input
            id={`${id}-location`}
            className="input mono"
            value={location}
            placeholder={spec.placeholder}
            spellCheck={false}
            onChange={(e) => setLocation(e.target.value)}
            aria-describedby={`${id}-location-hint`}
          />
          <span className="field__hint" id={`${id}-location-hint`}>
            {spec.hint}
          </span>
        </div>
        {kind === "github" && (
          <div className="form-grid">
            <div className="field">
              <label className="field__label" htmlFor={`${id}-ref`}>
                Branch or tag
              </label>
              <input
                id={`${id}-ref`}
                className="input mono"
                value={ref}
                onChange={(e) => setRef(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-path`}>
                Skills folder
              </label>
              <input
                id={`${id}-path`}
                className="input mono"
                value={path}
                onChange={(e) => setPath(e.target.value)}
              />
            </div>
          </div>
        )}
      </fieldset>
    </Drawer>
  );
}
