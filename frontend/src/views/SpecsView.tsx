import { useId, useState, type FormEvent } from "react";
import { Check, FileText, FlaskConical, Hammer, Plus } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Spec, SpecQuestionRound } from "../api/types";
import { LoadError, LoadingState } from "../components/States";
import { TaskBoard } from "../components/TaskBoard";
import { CharCount } from "../components/ui/CharCount";
import { Select } from "../components/ui/Select";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { useKeptState } from "../lib/persist";
import { SPEC_SELECTED_KEY, specStatus } from "../lib/specs";
import { toast } from "../lib/toast";

const REQUEST_MAX = 8000;

/** Turn a request into an agreed specification before anyone builds it. */
export function SpecsView() {
  const specs = useResource(api.listSpecs);
  useProjectEvents(["spec."], specs.reload);
  const [selectedId, setSelectedId] = useKeptState<string | null>(SPEC_SELECTED_KEY, null);
  const list = Array.isArray(specs.data) ? specs.data : [];
  const selected = list.find((spec) => spec.id === selectedId) ?? null;

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">Specs</h1>
          <p className="page__lede">
            Agree on what to build before anyone builds it: answer the questions, sign off the
            spec, then start the work.
          </p>
        </div>
        {selected && (
          <button type="button" className="btn btn--primary" onClick={() => setSelectedId(null)}>
            <Plus size={16} aria-hidden /> New spec
          </button>
        )}
      </header>

      {specs.error && !specs.data && <LoadError message={specs.error} onRetry={specs.reload} />}
      {specs.loading && !specs.data && <LoadingState label="Loading specs…" />}

      {specs.data && (
        <div className="specs-layout" data-empty={list.length === 0}>
          {list.length > 0 && (
            <nav className="ws-list specs-list" aria-label="Specs">
              {list.map((spec) => {
                const status = specStatus(spec.status);
                return (
                  <button
                    key={spec.id}
                    type="button"
                    className="ws-list__item"
                    aria-current={spec.id === selectedId ? "true" : undefined}
                    onClick={() => setSelectedId(spec.id)}
                  >
                    <span className="ws-list__name">
                      <FileText size={14} aria-hidden /> {spec.title}
                    </span>
                    <span className="badge specs-list__status" data-status={status.tone}>
                      {status.label}
                    </span>
                  </button>
                );
              })}
            </nav>
          )}
          <div className="specs-layout__main">
            {selected ? (
              <SpecDetail key={selected.id} spec={selected} onChanged={specs.reload} />
            ) : (
              <NewSpec
                isFirst={list.length === 0}
                onCreated={async (spec) => {
                  setSelectedId(spec.id);
                  await specs.reload();
                }}
              />
            )}
          </div>
        </div>
      )}

      <TaskBoard />
    </div>
  );
}

function NewSpec({
  isFirst,
  onCreated,
}: {
  isFirst: boolean;
  onCreated: (spec: Spec) => unknown;
}) {
  const id = useId();
  const providers = useResource(api.listProviders);
  const workspaces = useResource(api.listWorkspaces);
  const [request, setRequest] = useKeptState("specs.draft", "");
  const [providerId, setProviderId] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isMissing, setMissing] = useState(false);
  const providerList = Array.isArray(providers.data) ? providers.data : [];
  const workspaceList = Array.isArray(workspaces.data) ? workspaces.data : [];
  const provider = providerId || providerList[0]?.id || "";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!request.trim()) {
      setMissing(true);
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const spec = await api.createSpec({
        request,
        provider_id: provider,
        ...(workspaceId ? { workspace_id: workspaceId } : {}),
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
      className="panel stack"
      aria-labelledby={`${id}-title`}
      onSubmit={(event) => void submit(event)}
      noValidate
    >
      <div>
        <h2 className="panel__title specs-title" id={`${id}-title`}>
          {isFirst ? "Write your first spec" : "New spec"}
        </h2>
        <p className="field__hint">
          Describe the need in your own words. You get questions back where it is unclear.
        </p>
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-request`}>
          What do you need?
        </label>
        <textarea
          id={`${id}-request`}
          className="textarea"
          rows={4}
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
            Model
          </label>
          <Select
            id={`${id}-model`}
            value={provider}
            options={providerList.map((item) => ({ value: item.id, label: item.name }))}
            onChange={setProviderId}
            placeholder="No model connected"
          />
          {providers.data && providerList.length === 0 && (
            <span className="field__hint">
              <a href={routeHref.providers}>Connect a provider</a> to start a spec.
            </span>
          )}
          {providers.error && !providers.data && (
            <span className="field__error" role="alert">
              {providers.error}
            </span>
          )}
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-workspace`}>
            Workspace
          </label>
          <Select
            id={`${id}-workspace`}
            value={workspaceId}
            options={[
              { value: "", label: "Default" },
              ...workspaceList.map((item) => ({ value: item.id, label: item.name })),
            ]}
            onChange={setWorkspaceId}
          />
        </div>
      </div>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button
          className="btn btn--primary"
          type="submit"
          disabled={busy || !provider}
          aria-busy={busy}
        >
          {busy ? "Reading your request…" : "Start spec"}
        </button>
      </div>
    </form>
  );
}

function SpecDetail({ spec, onChanged }: { spec: Spec; onChanged: () => unknown }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const status = specStatus(spec.status);

  const act = async (action: () => Promise<unknown>, done?: string) => {
    setError(null);
    setBusy(true);
    try {
      await action();
      if (done) toast(done);
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const open = spec.status === "clarifying" ? spec.rounds[spec.rounds.length - 1] : undefined;

  return (
    <section className="panel stack" aria-labelledby="spec-title" aria-busy={busy}>
      <header className="specs-head">
        <h2 className="panel__title specs-title" id="spec-title">
          {spec.title}
        </h2>
        <span className="badge" data-status={status.tone}>
          {status.label}
        </span>
        {spec.path && (
          <p className="field__hint specs-head__meta">
            Version {spec.version}, committed as <code>{spec.path}</code>
          </p>
        )}
      </header>
      {spec.content && (
        <div
          className="code-block specs-content"
          role="region"
          aria-label="Specification"
          tabIndex={0}
        >
          {spec.content}
        </div>
      )}
      {open && (
        <Questions
          key={spec.rounds.length}
          round={open}
          busy={busy}
          onAnswer={(answers) => act(() => api.answerSpec(spec.id, answers))}
        />
      )}
      {spec.path && (
        <Editor
          key={spec.version}
          content={spec.content}
          busy={busy}
          onSave={(text) => act(() => api.editSpec(spec.id, text), "New version saved")}
        />
      )}
      {spec.status === "drafted" && (
        <SignOff
          busy={busy}
          onApprove={() => act(() => api.approveSpec(spec.id), "Spec and plan approved")}
          onReject={(reason) =>
            act(() => api.rejectSpec(spec.id, reason), "Sent back with your notes")
          }
        />
      )}
      {spec.status === "approved" && (
        <div className="form-actions">
          <button
            className="btn btn--primary"
            type="button"
            disabled={busy}
            onClick={() =>
              void act(async () => {
                const run = await api.implementSpec(spec.id);
                navigate(routeHref.run(run.id));
              })
            }
          >
            <Hammer size={16} aria-hidden /> Start the work
          </button>
        </div>
      )}
      {spec.status === "ready" && (
        <div className="form-actions">
          <button
            className="btn btn--primary"
            type="button"
            disabled={busy}
            onClick={() => void act(() => api.writeSpec(spec.id))}
          >
            <FileText size={16} aria-hidden /> Write the spec and plan
          </button>
          <button
            className="btn"
            type="button"
            disabled={busy}
            onClick={() => void act(() => api.prototypeSpec(spec.id))}
          >
            <FlaskConical size={16} aria-hidden /> Build a throwaway prototype
          </button>
        </div>
      )}
      {spec.status === "prototyping" && (
        <Feedback
          runId={spec.prototype_run_id}
          busy={busy}
          onSend={(text) => act(() => api.prototypeFeedback(spec.id, text), "Reaction saved")}
        />
      )}
      {busy && (
        <p className="working" role="status">
          Working…
        </p>
      )}
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function SignOff({
  busy,
  onApprove,
  onReject,
}: {
  busy: boolean;
  onApprove: () => unknown;
  onReject: (reason: string) => unknown;
}) {
  const id = useId();
  const [reason, setReason] = useState("");
  return (
    <div className="specs-decision stack">
      <div className="form-actions">
        <button
          className="btn btn--approve"
          type="button"
          disabled={busy}
          onClick={() => void onApprove()}
        >
          <Check size={16} aria-hidden /> Approve spec and plan
        </button>
      </div>
      <form
        className="field"
        onSubmit={(event) => {
          event.preventDefault();
          if (reason.trim()) onReject(reason);
        }}
      >
        <label className="field__label" htmlFor={`${id}-reason`}>
          Or say what to change
        </label>
        <div className="specs-inline">
          <input
            id={`${id}-reason`}
            className="input"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <button className="btn" type="submit" disabled={busy || !reason.trim()}>
            Send back
          </button>
        </div>
      </form>
    </div>
  );
}

function Editor({
  content,
  busy,
  onSave,
}: {
  content: string;
  busy: boolean;
  onSave: (content: string) => unknown;
}) {
  const id = useId();
  const [text, setText] = useState(content);
  return (
    <details className="specs-editor">
      <summary>Edit the spec</summary>
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          if (text.trim()) onSave(text);
        }}
      >
        <div className="field">
          <label className="field__label" htmlFor={`${id}-text`}>
            Spec text
          </label>
          <textarea
            id={`${id}-text`}
            className="textarea mono"
            rows={16}
            value={text}
            aria-describedby={`${id}-hint`}
            onChange={(event) => setText(event.target.value)}
          />
          <span className="field__hint" id={`${id}-hint`}>
            Saving commits a new version.
          </span>
        </div>
        <div className="form-actions">
          <button className="btn" type="submit" disabled={busy || text === content || !text.trim()}>
            Save new version
          </button>
          {text !== content && (
            <button className="btn btn--ghost" type="button" onClick={() => setText(content)}>
              Undo changes
            </button>
          )}
        </div>
      </form>
    </details>
  );
}

function Feedback({
  runId,
  busy,
  onSend,
}: {
  runId?: string | null;
  busy: boolean;
  onSend: (feedback: string) => unknown;
}) {
  const id = useId();
  const [text, setText] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    const confirmed = await confirmAction({
      message:
        "Save your reaction and delete the prototype? Its branch and anything changed on it are removed.",
      confirmLabel: "Discard prototype",
      tone: "danger",
    });
    if (confirmed) onSend(text);
  };

  return (
    <form className="specs-decision stack" onSubmit={(event) => void submit(event)}>
      {runId && <a href={routeHref.run(runId)}>Open the prototype task</a>}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-reaction`}>
          What do you think of it?
        </label>
        <textarea
          id={`${id}-reaction`}
          className="textarea textarea--short"
          rows={3}
          value={text}
          aria-describedby={`${id}-hint`}
          onChange={(event) => setText(event.target.value)}
        />
        <span className="field__hint" id={`${id}-hint`}>
          Saving your reaction deletes the prototype branch and anything changed on it.
        </span>
      </div>
      <div className="form-actions">
        <button className="btn btn--primary" type="submit" disabled={busy || !text.trim()}>
          Save and discard prototype
        </button>
      </div>
    </form>
  );
}

function Questions({
  round,
  busy,
  onAnswer,
}: {
  round: SpecQuestionRound;
  busy: boolean;
  onAnswer: (answers: string[]) => unknown;
}) {
  const id = useId();
  const [answers, setAnswers] = useState(() => round.questions.map(() => ""));
  const set = (index: number, value: string) =>
    setAnswers((current) => current.map((a, i) => (i === index ? value : a)));
  const answered = answers.filter((a) => a.trim()).length;

  return (
    <form
      className="specs-decision stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (answered === answers.length) onAnswer(answers);
      }}
    >
      {round.questions.map((question, index) => (
        <div className="field" key={question.text}>
          <label className="field__label" htmlFor={`${id}-${index}`}>
            {question.text}
          </label>
          {question.choices.length > 0 && (
            <div className="specs-choices" role="group" aria-label={`Suggested: ${question.text}`}>
              {question.choices.map((choice) => (
                <button
                  key={choice}
                  className="chip"
                  type="button"
                  aria-pressed={answers[index] === choice}
                  onClick={() => set(index, choice)}
                >
                  {choice}
                </button>
              ))}
            </div>
          )}
          <input
            id={`${id}-${index}`}
            className="input"
            maxLength={2000}
            placeholder={question.choices.length > 0 ? "Pick one or write your own" : undefined}
            value={answers[index]}
            onChange={(event) => set(index, event.target.value)}
          />
        </div>
      ))}
      <div className="form-actions">
        <button
          className="btn btn--primary"
          type="submit"
          disabled={busy || answered < answers.length}
        >
          Send answers
        </button>
        <span className="field__hint">
          {answered} of {answers.length} answered
        </span>
      </div>
    </form>
  );
}
