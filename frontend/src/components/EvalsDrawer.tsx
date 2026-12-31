import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, FlaskConical, Plus, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Agent, EvalCase, PackageEvalResult, Provider } from "../api/types";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { modelLabel } from "../lib/format";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

type Draft = { name: string; prompt: string; expect: string; reject: string };

const EMPTY: Draft = { name: "", prompt: "", expect: "", reject: "" };
const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
const toDraft = (c: EvalCase): Draft => ({
  ...c,
  expect: c.expect.join("\n"),
  reject: c.reject.join("\n"),
});
const toCase = (d: Draft): EvalCase => ({
  name: d.name.trim(),
  prompt: d.prompt.trim(),
  expect: lines(d.expect),
  reject: lines(d.reject),
});

type Props = { providers: readonly Provider[]; onClose: () => void };

/** Write an agent's tests, save them and run them against a model. */
export function EvalsDrawer({ agent, ...props }: Props & { agent: Agent | null }) {
  return agent && <LoadedEvals key={agent.id} agent={agent} {...props} />;
}

function LoadedEvals({ agent, ...props }: Props & { agent: Agent }) {
  const stored = useResource(useCallback(() => api.agentEvals(agent.id), [agent.id]));
  if (stored.data) return <Evals agent={agent} cases={stored.data.cases} {...props} />;
  return (
    <Drawer isOpen title={`Tests for ${agent.name}`} onClose={props.onClose}>
      {stored.error ? (
        <LoadError message={stored.error} onRetry={stored.reload} />
      ) : (
        <LoadingState label="Loading tests…" rows={2} />
      )}
    </Drawer>
  );
}

function Evals({ agent, cases, providers, onClose }: Props & { agent: Agent; cases: EvalCase[] }) {
  const [drafts, setDrafts] = useState<Draft[]>(() => cases.map(toDraft));
  const [saved, setSaved] = useState(() => JSON.stringify(cases.map(toDraft)));
  const [chosen, setChosen] = useState("");
  const [results, setResults] = useState<PackageEvalResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [wasTried, setTried] = useState(false);
  const [busy, setBusy] = useState<"save" | "run" | null>(null);
  const resultsRef = useRef<HTMLElement>(null);
  const target = chosen || agent.provider_id || providers[0]?.id;

  // Results come above the tests: bring them into view, for eyes and for screen readers.
  useEffect(() => {
    if (!results) return;
    resultsRef.current?.focus({ preventScroll: true });
    resultsRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [results]);

  const close = async () => {
    const isDirty = JSON.stringify(drafts) !== saved;
    const canClose =
      !isDirty ||
      (await confirmAction({
        message: "Close without saving your changes to these tests?",
        confirmLabel: "Discard changes",
        tone: "danger",
      }));
    if (canClose) onClose();
  };

  const act = async (kind: "save" | "run") => {
    if (busy) return;
    setTried(true);
    if (drafts.some((d) => !d.name.trim() || !d.prompt.trim())) {
      setError("Every test needs a name and a prompt.");
      return;
    }
    setBusy(kind);
    setError(null);
    setResults(null);
    try {
      await api.saveAgentEvals(agent.id, drafts.map(toCase));
      setSaved(JSON.stringify(drafts));
      if (kind === "run" && target) setResults(await api.runAgentEvals(agent.id, target));
      else toast("Tests saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const change = (index: number, next: Partial<Draft>) => {
    setError(null);
    setDrafts((list) => list.map((d, i) => (i === index ? { ...d, ...next } : d)));
  };

  return (
    <Drawer
      isOpen
      title={`Tests for ${agent.name}`}
      description="Each prompt is sent with the agent’s instructions and no tools."
      onClose={() => void close()}
      onSubmit={() => void act("save")}
      footer={
        <>
          {providers.length > 0 && drafts.length > 0 && (
            <button
              type="button"
              className="btn"
              disabled={busy !== null}
              onClick={() => void act("run")}
            >
              <FlaskConical size={15} aria-hidden />
              {busy === "run" ? "Running the tests…" : "Save and run"}
            </button>
          )}
          <button type="submit" className="btn btn--primary" disabled={busy !== null}>
            {busy === "save" ? "Saving…" : "Save tests"}
          </button>
        </>
      }
    >
      {results && (
        <section ref={resultsRef} tabIndex={-1} className="eval-results" aria-label="Results">
          <h3 className="field__label">
            {results.filter((r) => r.passed).length} of {results.length} passed
          </h3>
          <ul className="package-results">
            {results.map((r) => (
              <li key={r.name} data-passed={r.passed}>
                {r.passed ? <CheckCircle2 size={15} aria-hidden /> : <XCircle size={15} aria-hidden />}
                <span>
                  <strong dir="auto">{r.name}</strong> {r.detail}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {drafts.length === 0 && (
        <div className="empty">
          <FlaskConical size={24} aria-hidden />
          <h3 className="empty__title">No tests yet</h3>
          <p>
            A test sends one prompt and checks the reply for words you expect. Run them after you
            change the instructions or the model.
          </p>
        </div>
      )}
      {drafts.map((draft, index) => (
        <TestFields
          key={index}
          number={index + 1}
          draft={draft}
          showsMissing={wasTried}
          onChange={(next) => change(index, next)}
          onRemove={() => setDrafts(drafts.filter((_, i) => i !== index))}
        />
      ))}
      <div className="form-actions">
        <button type="button" className="btn" onClick={() => setDrafts([...drafts, EMPTY])}>
          <Plus size={15} aria-hidden /> Add test
        </button>
      </div>
      {providers.length > 0 && drafts.length > 0 && (
        <div className="field">
          <span className="field__label">Model to test with</span>
          <Select
            aria-label="Model to test with"
            value={target ?? ""}
            options={providers.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) }))}
            onChange={setChosen}
          />
        </div>
      )}
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}

type FieldsProps = {
  number: number;
  draft: Draft;
  /** Mark the empty required fields. */
  showsMissing: boolean;
  onChange: (next: Partial<Draft>) => void;
  onRemove: () => void;
};

function TestFields({ number, draft, showsMissing, onChange, onRemove }: FieldsProps) {
  const isMissing = (value: string) => showsMissing && !value.trim();
  const area = (key: "prompt" | "expect" | "reject", label: string, rows: number) => (
    <label className="field">
      <span dir="auto" className="field__label">{label}</span>
      <textarea
        className="textarea textarea--short"
        rows={rows}
        value={draft[key]}
        aria-invalid={key === "prompt" && isMissing(draft.prompt)}
        onChange={(e) => onChange({ [key]: e.target.value })}
      />
    </label>
  );
  return (
    <fieldset className="form-section eval-test">
      <legend className="field__label">Test {number}</legend>
      <label className="field">
        <span className="field__label">Name</span>
        <input
          className="input"
          value={draft.name}
          maxLength={60}
          aria-invalid={isMissing(draft.name)}
          onChange={(e) => onChange({ name: e.target.value })}
        />
      </label>
      {area("prompt", "Prompt", 3)}
      {area("expect", "The reply must contain (optional, one per line)", 2)}
      {area("reject", "The reply must not contain (optional, one per line)", 2)}
      <div className="form-actions">
        <button
          type="button"
          className="btn btn--ghost btn--danger"
          aria-label={`Remove test ${number}`}
          onClick={onRemove}
        >
          <Trash2 size={15} aria-hidden /> Remove test
        </button>
      </div>
    </fieldset>
  );
}
