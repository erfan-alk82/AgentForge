import { useId } from "react";
import type { MemoryInput, MemoryKind } from "../api/types";
import {
  confidenceLabel,
  MAX_BODY,
  MAX_PATHS,
  MAX_TITLE,
  MEMORY_KINDS,
  parsePaths,
  pathProblem,
} from "../lib/memory";

/** What the form edits: paths stay as typed text until saved. */
export type MemoryDraft = Omit<MemoryInput, "paths"> & { pathsText: string };

export const EMPTY_DRAFT: MemoryDraft = {
  kind: "decision",
  title: "",
  body: "",
  pathsText: "",
  confidence: 1,
};

export function toInput(draft: MemoryDraft): MemoryInput {
  const { pathsText, ...rest } = draft;
  return { ...rest, title: rest.title.trim(), body: rest.body.trim(), paths: parsePaths(pathsText) };
}

type Problems = { title?: string; paths?: string };

/** What would stop the draft from saving. */
export function draftProblems(draft: MemoryDraft): Problems {
  const problems: Problems = {};
  if (!draft.title.trim()) problems.title = "Give it a one-line title.";
  const paths = parsePaths(draft.pathsText);
  const bad = paths.map(pathProblem).find(Boolean);
  if (bad) problems.paths = bad;
  else if (paths.length > MAX_PATHS) problems.paths = `Up to ${MAX_PATHS} files or folders.`;
  return problems;
}

type Props = {
  draft: MemoryDraft;
  onChange: (draft: MemoryDraft) => void;
  /** Show problems only after the user tried to save. */
  showProblems: boolean;
};

export function MemoryForm({ draft, onChange, showProblems }: Props) {
  const id = useId();
  const problems = showProblems ? draftProblems(draft) : {};
  const set = <K extends keyof MemoryDraft>(key: K, value: MemoryDraft[K]) =>
    onChange({ ...draft, [key]: value });
  const kindHint = MEMORY_KINDS.find((k) => k.value === draft.kind)?.hint;
  const percent = Math.round(draft.confidence * 100);

  return (
    <div className="memory-form">
      <div className="field">
        <label className="field__label" htmlFor={`${id}-kind`}>
          Kind
        </label>
        <select
          id={`${id}-kind`}
          className="select"
          value={draft.kind}
          aria-describedby={`${id}-kind-hint`}
          onChange={(e) => set("kind", e.target.value as MemoryKind)}
        >
          {MEMORY_KINDS.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </select>
        <span className="field__hint" id={`${id}-kind-hint`}>
          {kindHint}
        </span>
      </div>

      <div className="field">
        <label className="field__label" htmlFor={`${id}-title`}>
          Title
        </label>
        <input
          id={`${id}-title`}
          className="input"
          value={draft.title}
          maxLength={MAX_TITLE}
          placeholder="Auth tokens are JWTs, not server sessions"
          aria-invalid={Boolean(problems.title)}
          aria-describedby={problems.title ? `${id}-title-error` : undefined}
          onChange={(e) => set("title", e.target.value)}
        />
        {problems.title && (
          <span className="field__error" id={`${id}-title-error`}>
            {problems.title}
          </span>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor={`${id}-body`}>
          Details
        </label>
        <textarea
          id={`${id}-body`}
          className="textarea"
          value={draft.body}
          maxLength={MAX_BODY}
          rows={4}
          placeholder="Why, what was rejected, how it was fixed…"
          aria-describedby={`${id}-body-hint`}
          onChange={(e) => set("body", e.target.value)}
        />
        <span className="field__hint" id={`${id}-body-hint`}>
          {draft.body.length} / {MAX_BODY}
        </span>
      </div>

      <div className="field">
        <label className="field__label" htmlFor={`${id}-paths`}>
          Files and folders
        </label>
        <textarea
          id={`${id}-paths`}
          className="textarea textarea--short mono"
          value={draft.pathsText}
          rows={2}
          placeholder={"src/auth/\nsrc/api/login.py"}
          aria-invalid={Boolean(problems.paths)}
          aria-describedby={`${id}-paths-hint${problems.paths ? ` ${id}-paths-error` : ""}`}
          onChange={(e) => set("pathsText", e.target.value)}
        />
        <span className="field__hint" id={`${id}-paths-hint`}>
          One per line, relative to the workspace; end folders with /. Agents see a decision
          whenever they change one of its files.
        </span>
        {problems.paths && (
          <span className="field__error" id={`${id}-paths-error`}>
            {problems.paths}
          </span>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor={`${id}-confidence`}>
          Confidence{" "}
          <span className="memory-form__value">
            {percent}% · {confidenceLabel(draft.confidence)}
          </span>
        </label>
        <input
          id={`${id}-confidence`}
          className="range"
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={draft.confidence}
          aria-valuetext={`${percent}% — ${confidenceLabel(draft.confidence)}`}
          aria-describedby={`${id}-confidence-hint`}
          onChange={(e) => set("confidence", Number(e.target.value))}
        />
        <span className="field__hint" id={`${id}-confidence-hint`}>
          Less certain items rank lower when agents recall.
        </span>
      </div>
    </div>
  );
}
