import { useId, useState } from "react";
import { CheckCircle2, ExternalLink, UploadCloud } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { PublishInput, PublishResult, Skill } from "../api/types";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";
import { Drawer } from "./Drawer";

const REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;
const GIT_NAME = /^[A-Za-z0-9._/-]{0,200}$/;

type Errors = Partial<Record<"repo" | "branch" | "path", string>>;

export function validatePublish(input: PublishInput): Errors {
  const errors: Errors = {};
  const repo = input.repo.trim().replace(/^https:\/\/github\.com\//, "").replace(/\/+$/, "");
  if (!REPO.test(repo)) errors.repo = "Use owner/repository, e.g. me/my-skills.";
  const branch = (input.branch ?? "").trim();
  if (!branch || !GIT_NAME.test(branch) || branch.includes("..")) {
    errors.branch = "Enter a branch name.";
  }
  const path = (input.path ?? "").trim();
  if (!GIT_NAME.test(path) || path.includes("..")) errors.path = "Use a folder path, e.g. skills.";
  return errors;
}

type Props = {
  skill: Skill | null;
  onClose: () => void;
};

/** Commit one of your own skills to a GitHub repository as <folder>/<name>/SKILL.md. */
export function SkillPublish({ skill, onClose }: Props) {
  const github = useResource(api.githubStatus);
  const [target, setTarget] = useKeptState<PublishInput>("skills.publish", {
    repo: "",
    branch: "main",
    path: "skills",
  });
  const [message, setMessage] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [isPublishing, setPublishing] = useState(false);
  const [shown, setShown] = useState<Skill | null>(null);
  const id = useId();
  if (skill?.id !== shown?.id) {
    setShown(skill);
    setResult(null);
    setError(null);
    setErrors({});
    setMessage("");
  }
  const isConnected = github.data?.connected ?? false;

  const publish = async () => {
    if (!skill) return;
    const found = validatePublish(target);
    setErrors(found);
    if (Object.keys(found).length) return;
    setPublishing(true);
    setError(null);
    try {
      setResult(await api.publishSkill(skill.id, { ...target, message }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPublishing(false);
    }
  };

  const field = (key: "repo" | "branch" | "path", label: string, placeholder: string) => (
    <div className="field">
      <label dir="auto" className="field__label" htmlFor={`${id}-${key}`}>
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        className="input mono"
        value={target[key] ?? ""}
        placeholder={placeholder}
        aria-invalid={errors[key] !== undefined}
        aria-describedby={errors[key] ? `${id}-${key}-error` : undefined}
        onChange={(e) => setTarget({ ...target, [key]: e.target.value })}
      />
      {errors[key] && (
        <p dir="auto" id={`${id}-${key}-error`} className="field__error">
          {errors[key]}
        </p>
      )}
    </div>
  );

  return (
    <Drawer
      isOpen={skill !== null}
      title={skill ? `Publish ${skill.name}` : "Publish"}
      description="Commits SKILL.md to a GitHub repository with your connected account."
      onClose={onClose}
      onSubmit={() => void publish()}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            {result ? "Done" : "Cancel"}
          </button>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={!isConnected || isPublishing}
          >
            <UploadCloud size={15} aria-hidden /> {isPublishing ? "Publishing…" : "Publish"}
          </button>
        </>
      }
    >
      {github.data && !isConnected && (
        <p className="perm__warning" role="note">
          Connect GitHub in Integrations first. The token needs write access to the repository.
        </p>
      )}
      {error && (
        <p dir="auto" className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <p className="notice notice--ok" role="status">
          <CheckCircle2 size={16} aria-hidden /> {result.created ? "Published" : "Updated"}.{" "}
          <a href={result.url} target="_blank" rel="noopener noreferrer">
            View on GitHub <ExternalLink size={12} aria-hidden />
          </a>
        </p>
      )}
      {field("repo", "Repository", "owner/my-skills")}
      {field("branch", "Branch", "main")}
      {field("path", "Folder", "skills")}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-message`}>
          Commit message <span className="field__hint">· optional</span>
        </label>
        <input
          id={`${id}-message`}
          className="input"
          value={message}
          maxLength={200}
          placeholder={skill ? `Publish skill ${skill.id}` : ""}
          onChange={(e) => setMessage(e.target.value)}
        />
      </div>
      <p className="field__hint">
        Publishing an existing file updates it. Others can then add the repository as a GitHub skill
        source.
      </p>
    </Drawer>
  );
}
