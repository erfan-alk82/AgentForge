import { useEffect, useState } from "react";
import { CheckCircle2, FlaskConical, Plus, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Agent, EvalCase, PackageEvalResult, Provider } from "../api/types";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadingState } from "./States";
import { Select } from "./ui/Select";

type Draft = { name: string; prompt: string; expect: string; reject: string };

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

/** Write an agent's tests, save them and run them against a model. */
export function EvalsDrawer({
  agent,
  providers,
  onClose,
}: {
  agent: Agent | null;
  providers: readonly Provider[];
  onClose: () => void;
}) {
  if (!agent) return null;
  return <Evals key={agent.id} agent={agent} providers={providers} onClose={onClose} />;
}

function Evals({
  agent,
  providers,
  onClose,
}: {
  agent: Agent;
  providers: readonly Provider[];
  onClose: () => void;
}) {
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [results, setResults] = useState<PackageEvalResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setBusy] = useState(false);
  const target = chosen || agent.provider_id || providers[0]?.id;

  useEffect(() => {
    api
      .agentEvals(agent.id)
      .then(({ cases }) => setDrafts(cases.map(toDraft)))
      .catch((err) => setError(errorMessage(err)));
  }, [agent.id]);

  const act = async (run: boolean) => {
    if (!drafts) return;
    if (drafts.some((d) => !d.name.trim() || !d.prompt.trim())) {
      setError("Every test needs a name and a prompt.");
      return;
    }
    setBusy(true);
    setError(null);
    setResults(null);
    try {
      await api.saveAgentEvals(agent.id, drafts.map(toCase));
      if (run && target) setResults(await api.runAgentEvals(agent.id, target));
      else toast("Tests saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const change = (index: number, key: keyof Draft, value: string) =>
    setDrafts((list) => list?.map((d, i) => (i === index ? { ...d, [key]: value } : d)) ?? null);

  const field = (index: number, key: keyof Draft, label: string, rows = 1) => (
    <label className="field">
      <span className="field__label">{label}</span>
      {rows === 1 ? (
        <input
          className="input"
          value={drafts![index]![key]}
          maxLength={60}
          onChange={(e) => change(index, key, e.target.value)}
        />
      ) : (
        <textarea
          className="input"
          rows={rows}
          value={drafts![index]![key]}
          onChange={(e) => change(index, key, e.target.value)}
        />
      )}
    </label>
  );

  return (
    <Drawer
      isOpen
      title={`Tests for ${agent.name}`}
      description="Each prompt is sent with the agent’s instructions and no tools."
      onClose={onClose}
      onSubmit={() => void act(false)}
      footer={
        <>
          {providers.length > 0 && (
            <>
              <Select
                aria-label="Model to test with"
                value={target ?? ""}
                options={providers.map((p) => ({ value: p.id, label: p.name }))}
                onChange={setChosen}
              />
              <button
                type="button"
                className="btn"
                disabled={isBusy || !drafts?.length}
                onClick={() => void act(true)}
              >
                <FlaskConical size={15} aria-hidden /> {isBusy ? "Working…" : "Save and run"}
              </button>
            </>
          )}
          <button type="submit" className="btn btn--primary" disabled={isBusy || !drafts}>
            Save
          </button>
        </>
      }
    >
      <div className="stack">
        {error && (
          <div className="notice notice--error" role="alert">
            {error}
          </div>
        )}
        {!drafts && !error && <LoadingState label="Loading tests…" rows={2} />}
        {results && (
          <ul className="package-results" aria-label="Results">
            {results.map((r) => (
              <li key={r.name} data-passed={r.passed}>
                {r.passed ? <CheckCircle2 size={15} aria-hidden /> : <XCircle size={15} aria-hidden />}
                <span>
                  {r.name}: {r.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
        {drafts?.map((_, index) => (
          <fieldset key={index} className="form-section">
            <legend className="field__label">Test {index + 1}</legend>
            {field(index, "name", "Name")}
            {field(index, "prompt", "Prompt", 3)}
            {field(index, "expect", "The reply must contain (one per line)", 2)}
            {field(index, "reject", "The reply must not contain (one per line)", 2)}
            <button
              type="button"
              className="btn btn--ghost btn--danger"
              onClick={() => setDrafts(drafts.filter((_, i) => i !== index))}
            >
              <Trash2 size={15} aria-hidden /> Remove test
            </button>
          </fieldset>
        ))}
        {drafts && (
          <button
            type="button"
            className="btn"
            onClick={() => setDrafts([...drafts, { name: "", prompt: "", expect: "", reject: "" }])}
          >
            <Plus size={15} aria-hidden /> Add test
          </button>
        )}
      </div>
    </Drawer>
  );
}
