import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ArrowLeft } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { Spec } from "../../api/types";
import { routeHref } from "../../hooks/useHashRoute";
import { useResource } from "../../hooks/useResource";
import { modelLabel } from "../../lib/format";
import { useKeptState } from "../../lib/persist";
import { LoadError } from "../States";
import { CharCount } from "../ui/CharCount";
import { Select } from "../ui/Select";
import { SpecSteps } from "./SpecSteps";

const REQUEST_MAX = 8000;

/** The first step: a need in the person's own words. */
export function NewSpec({
  isFirst,
  onCreated,
  onBack,
}: {
  isFirst: boolean;
  onCreated: (spec: Spec) => unknown;
  onBack: () => void;
}) {
  const id = useId();
  const field = useRef<HTMLTextAreaElement>(null);
  const providers = useResource(api.listProviders);
  const workspaces = useResource(api.listWorkspaces);
  const [request, setRequest] = useKeptState("specs.draft", "");
  const [providerId, setProviderId] = useKeptState("specs.provider", "");
  const [workspaceId, setWorkspaceId] = useKeptState("specs.workspace", "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isMissing, setMissing] = useState(false);
  const [hasGit, setHasGit] = useState(true);
  const providerList = Array.isArray(providers.data) ? providers.data : [];
  const workspaceList = Array.isArray(workspaces.data) ? workspaces.data : [];
  const provider = (providerList.find((item) => item.id === providerId) ?? providerList[0])?.id ?? "";
  const workspace = workspaceList.some((item) => item.id === workspaceId) ? workspaceId : "";
  const defaultFolder = workspaceList.find((item) => item.is_default);
  const folder = workspaceList.find((item) => item.id === workspace) ?? defaultFolder;
  const loadError = (!providers.data && providers.error) || (!workspaces.data && workspaces.error);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!request.trim()) {
      setMissing(true);
      field.current?.focus();
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const spec = await api.createSpec({
        request,
        provider_id: provider,
        ...(workspace ? { workspace_id: workspace } : {}),
      });
      setRequest("");
      await onCreated(spec);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="panel spec"
      aria-labelledby={`${id}-title`}
      onSubmit={(event) => void submit(event)}
      noValidate
    >
      {!isFirst && (
        <button type="button" className="btn btn--ghost spec__back" onClick={onBack}>
          <ArrowLeft size={16} aria-hidden /> All specs
        </button>
      )}
      <div>
        <h2 className="panel__title spec__title" id={`${id}-title`}>
          {isFirst ? "Write your first spec" : "New spec"}
        </h2>
        <p className="spec-next__text">
          Describe the need in your own words. You get questions back where it is unclear.
        </p>
      </div>
      {isFirst && <SpecSteps current={-1} />}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-request`}>
          What do you need?
        </label>
        <textarea dir="auto"
          ref={field}
          id={`${id}-request`}
          className="textarea"
          data-new-spec
          rows={5}
          maxLength={REQUEST_MAX}
          value={request}
          aria-invalid={isMissing || undefined}
          aria-describedby={isMissing ? `${id}-request-error` : undefined}
          onChange={(event) => {
            setRequest(event.target.value);
            setMissing(false);
          }}
          placeholder="e.g. “Let people reset their password by email.”"
        />
        {isMissing && (
          <span className="field__error" id={`${id}-request-error`} role="alert">
            Describe what you need first.
          </span>
        )}
        <CharCount length={request.length} max={REQUEST_MAX} />
      </div>
      <div className="form-grid">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-model`}>
            Model that asks and writes
          </label>
          <Select
            id={`${id}-model`}
            value={provider}
            options={providerList.map((item) => ({
              value: item.id,
              label: modelLabel(item.name, item.model),
            }))}
            onChange={setProviderId}
            placeholder={providers.data ? "No model connected" : "Loading…"}
          />
          {providers.data && providerList.length === 0 && (
            <span className="field__hint">
              <a href={routeHref.providers}>Connect a provider</a> to start a spec.
            </span>
          )}
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-workspace`}>
            Workspace
          </label>
          <Select
            id={`${id}-workspace`}
            value={workspace}
            options={[
              { value: "", label: defaultFolder?.name ?? "Default" },
              ...workspaceList.filter((item) => !item.is_default).map((item) => ({ value: item.id, label: item.name })),
            ]}
            onChange={(value) => {
              setWorkspaceId(value);
              setHasGit(true);
            }}
            aria-describedby={hasGit ? undefined : `${id}-git`}
            aria-invalid={!hasGit}
          />
          {folder && <GitCheck key={folder.id} workspaceId={folder.id} onResult={setHasGit} />}
          {/* Specs are commits: said here, not after all the questions. */}
          {!hasGit && (
            <span className="field__error" id={`${id}-git`} role="status">
              This folder is not a git repository, and specs are saved as commits. Pick another
              workspace, <a href={routeHref.workspaces}>add one</a>, or run <code>git init</code> in it.
            </span>
          )}
        </div>
      </div>
      {loadError && (
        <LoadError
          message={loadError}
          onRetry={() => void Promise.all([providers.reload(), workspaces.reload()])}
        />
      )}
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button
          className="btn btn--primary"
          type="submit"
          disabled={busy || !provider || !hasGit}
          aria-busy={busy}
        >
          {busy ? "Reading your request…" : "Start spec"}
        </button>
      </div>
    </form>
  );
}

/** Asks whether the folder is a git repository; the form says it and holds back its button. */
function GitCheck({
  workspaceId,
  onResult,
}: {
  workspaceId: string;
  onResult: (hasGit: boolean) => void;
}) {
  const load = useCallback(() => api.workspaceOverview(workspaceId), [workspaceId]);
  const { data } = useResource(load);
  const hasGit = !data?.exists || data.git !== null;
  useEffect(() => onResult(hasGit), [hasGit, onResult]);
  return null;
}
