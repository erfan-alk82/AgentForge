import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Spec, SpecQuestionRound } from "../api/types";
import { TaskBoard } from "../components/TaskBoard";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";

const STATUS_LABEL: Record<string, string> = {
  clarifying: "Waiting for your answers",
  ready: "No open questions",
  prototyping: "Prototype out for feedback",
  drafted: "Waiting for sign-off",
  approved: "Approved",
};

/** Turn a request into an agreed specification before anyone builds it. */
export function SpecsView() {
  const specs = useResource(api.listSpecs);
  useProjectEvents(["spec."], specs.reload);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const list = specs.data ?? [];
  const selected = list.find((spec) => spec.id === selectedId) ?? null;

  return (
    <div className="page">
      <h1>Specs</h1>
      <NewSpec
        onCreated={async (spec) => {
          setSelectedId(spec.id);
          await specs.reload();
        }}
      />
      {specs.error && (
        <p className="field__error" role="alert">
          {specs.error}
        </p>
      )}
      {!specs.error && specs.data && list.length === 0 && (
        <p className="field__hint">No specs yet. Describe what you need above.</p>
      )}
      {list.length > 0 && (
        <ul className="stack">
          {list.map((spec) => (
            <li key={spec.id}>
              <button
                className="btn"
                type="button"
                aria-pressed={spec.id === selectedId}
                onClick={() => setSelectedId(spec.id)}
              >
                {spec.title}
              </button>{" "}
              <span className="field__hint">{STATUS_LABEL[spec.status] ?? spec.status}</span>
            </li>
          ))}
        </ul>
      )}
      {selected && <SpecDetail key={selected.id} spec={selected} onChanged={specs.reload} />}
      <TaskBoard />
    </div>
  );
}

function NewSpec({ onCreated }: { onCreated: (spec: Spec) => unknown }) {
  const providers = useResource(api.listProviders);
  const workspaces = useResource(api.listWorkspaces);
  const [request, setRequest] = useState("");
  const [providerId, setProviderId] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const provider = providerId || providers.data?.[0]?.id || "";

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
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
    <form className="panel stack" onSubmit={(event) => void submit(event)}>
      <label className="field">
        <span className="field__label">What do you need?</span>
        <textarea
          className="input"
          rows={3}
          required
          maxLength={8000}
          value={request}
          onChange={(event) => setRequest(event.target.value)}
        />
      </label>
      <label className="field">
        <span className="field__label">Model</span>
        <select
          className="input"
          value={provider}
          onChange={(event) => setProviderId(event.target.value)}
        >
          {providers.data?.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span className="field__label">Workspace</span>
        <select
          className="input"
          value={workspaceId}
          onChange={(event) => setWorkspaceId(event.target.value)}
        >
          <option value="">Default</option>
          {workspaces.data?.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button className="btn btn--primary" type="submit" disabled={busy || !provider}>
          {busy ? "Asking…" : "Start"}
        </button>
      </div>
    </form>
  );
}

function SpecDetail({ spec, onChanged }: { spec: Spec; onChanged: () => unknown }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    setBusy(true);
    try {
      await action();
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const open = spec.status === "clarifying" ? spec.rounds[spec.rounds.length - 1] : undefined;

  return (
    <section className="panel stack" aria-labelledby="spec-title">
      <h2 className="panel__title" id="spec-title">
        {spec.title}
      </h2>
      <pre style={{ whiteSpace: "pre-wrap" }}>{spec.content}</pre>
      {open && (
        <Questions
          key={spec.rounds.length}
          round={open}
          busy={busy}
          onAnswer={(answers) => act(() => api.answerSpec(spec.id, answers))}
        />
      )}
      {spec.path && (
        <p className="field__hint">
          Version {spec.version}, committed as <code>{spec.path}</code>
        </p>
      )}
      {spec.path && (
        <Editor
          key={spec.version}
          content={spec.content}
          busy={busy}
          onSave={(text) => act(() => api.editSpec(spec.id, text))}
        />
      )}
      {spec.status === "drafted" && (
        <SignOff
          busy={busy}
          onApprove={() => act(() => api.approveSpec(spec.id))}
          onReject={(reason) => act(() => api.rejectSpec(spec.id, reason))}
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
            Start the work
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
            Write the spec and plan
          </button>
          <button
            className="btn"
            type="button"
            disabled={busy}
            onClick={() => void act(() => api.prototypeSpec(spec.id))}
          >
            Build a throwaway prototype
          </button>
        </div>
      )}
      {spec.status === "prototyping" && (
        <Feedback
          runId={spec.prototype_run_id}
          busy={busy}
          onSend={(text) => act(() => api.prototypeFeedback(spec.id, text))}
        />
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
  const [reason, setReason] = useState("");
  return (
    <div className="stack">
      <div className="form-actions">
        <button
          className="btn btn--primary"
          type="button"
          disabled={busy}
          onClick={() => void onApprove()}
        >
          Approve spec and plan
        </button>
      </div>
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          onReject(reason);
        }}
      >
        <label className="field">
          <span className="field__label">Or say what to change</span>
          <input
            className="input"
            required
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </label>
        <div className="form-actions">
          <button className="btn" type="submit" disabled={busy}>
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
  const [text, setText] = useState(content);
  return (
    <details>
      <summary>Edit the spec</summary>
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(text);
        }}
      >
        <label className="field">
          <span className="field__label">Spec text</span>
          <textarea
            className="input"
            rows={16}
            required
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <span className="field__hint">Saving commits a new version.</span>
        </label>
        <div className="form-actions">
          <button className="btn" type="submit" disabled={busy || text === content}>
            Save new version
          </button>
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
  const [text, setText] = useState("");
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        onSend(text);
      }}
    >
      {runId && <a href={routeHref.run(runId)}>Open the prototype task</a>}
      <label className="field">
        <span className="field__label">What do you think of it?</span>
        <textarea
          className="input"
          rows={3}
          required
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <span className="field__hint">
          Saving your reaction deletes the prototype branch and anything changed on it.
        </span>
      </label>
      <div className="form-actions">
        <button className="btn btn--primary" type="submit" disabled={busy}>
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
  const [answers, setAnswers] = useState(() => round.questions.map(() => ""));
  const set = (index: number, value: string) =>
    setAnswers((current) => current.map((a, i) => (i === index ? value : a)));

  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        onAnswer(answers);
      }}
    >
      {round.questions.map((question, index) => (
        <label className="field" key={question.text}>
          <span className="field__label">{question.text}</span>
          <input
            className="input"
            required
            maxLength={2000}
            list={`choices-${index}`}
            value={answers[index]}
            onChange={(event) => set(index, event.target.value)}
          />
          <datalist id={`choices-${index}`}>
            {question.choices.map((choice) => (
              <option key={choice} value={choice} />
            ))}
          </datalist>
          {question.choices.length > 0 && (
            <span className="form-actions">
              {question.choices.map((choice) => (
                <button key={choice} className="btn" type="button" onClick={() => set(index, choice)}>
                  {choice}
                </button>
              ))}
            </span>
          )}
        </label>
      ))}
      <div className="form-actions">
        <button className="btn btn--primary" type="submit" disabled={busy}>
          {busy ? "Sending…" : "Send answers"}
        </button>
      </div>
    </form>
  );
}
