import { useId, useState } from "react";
import { ArrowDown, ArrowUp, CheckCircle2, Loader2, Play, X, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { AgentTestResult, ModelParams, Provider } from "../api/types";
import { Select } from "./ui/Select";
import { modelLabel } from "../lib/format";

type Props = {
  params: ModelParams;
  fallbacks: readonly string[];
  /** The agent's fixed provider, if it has one. */
  providerId: string | null;
  instructions: string;
  providers: readonly Provider[];
  onParamsChange: (params: ModelParams) => void;
  onFallbacksChange: (ids: string[]) => void;
};

const MAX_FALLBACKS = 5;

const TRUNCATION = [
  { value: "drop_oldest", label: "Drop the oldest exchanges" },
  { value: "trim_tool_output", label: "Shorten old tool output first" },
  { value: "summarize", label: "Summarize older history" },
  { value: "error", label: "Stop with an error" },
] as const;

const numberOrNull = (text: string): number | null => {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
};

/** Per-agent model parameters, fallback order and a prompt to try them with. */
export function AgentModelSettings(props: Props) {
  const { params, fallbacks, providers, onParamsChange, onFallbacksChange } = props;
  const id = useId();
  const patch = (change: Partial<ModelParams>) => onParamsChange({ ...params, ...change });
  const nameOf = (providerId: string) =>
    providers.find((p) => p.id === providerId)?.name ?? "Removed provider";
  const available = providers.filter(
    (p) => p.id !== props.providerId && !fallbacks.includes(p.id),
  );
  const move = (index: number, delta: number) => {
    const next = [...fallbacks];
    [next[index], next[index + delta]] = [next[index + delta], next[index]];
    onFallbacksChange(next);
  };

  const numbers = [
    { key: "temperature", label: "Temperature", min: 0, max: 2, step: 0.1 },
    { key: "max_output_tokens", label: "Max output tokens", min: 1, max: 1_000_000, step: 1 },
    { key: "context_limit", label: "Context limit (tokens)", min: 1024, max: 10_000_000, step: 1 },
  ] as const;

  return (
    <>
      <section className="form-section" aria-labelledby={`${id}-params`}>
        <h3 className="form-section__title" id={`${id}-params`}>
          Model parameters
        </h3>
        <p className="field__hint">Leave a field empty to use the provider’s default.</p>
        <div className="form-grid">
          {numbers.map((field) => (
            <div className="field" key={field.key}>
              <label className="field__label" htmlFor={`${id}-${field.key}`}>
                {field.label}
              </label>
              <input
                id={`${id}-${field.key}`}
                className="input"
                type="number"
                min={field.min}
                max={field.max}
                step={field.step}
                placeholder="Default"
                value={params[field.key] ?? ""}
                onChange={(e) => patch({ [field.key]: numberOrNull(e.target.value) })}
              />
            </div>
          ))}
          <div className="field">
            <label className="field__label" htmlFor={`${id}-truncation`}>
              When over the context limit
            </label>
            <Select
              id={`${id}-truncation`}
              // Without a limit of its own, the agent summarizes at the model's window.
              value={params.context_limit == null ? "summarize" : (params.truncation ?? "drop_oldest")}
              disabled={params.context_limit == null}
              options={TRUNCATION.map((option) => ({ value: option.value, label: option.label }))}
              aria-describedby={`${id}-truncation-hint`}
              onChange={(next) => patch({ truncation: next as ModelParams["truncation"] })}
            />
            <span className="field__hint" id={`${id}-truncation-hint`}>
              With no limit set, older history is summarized before the model’s context window
              fills, if the window is known.
            </span>
          </div>
          <div className="field">
            <label className="field__label" htmlFor={`${id}-effort`}>
              Reasoning effort
            </label>
            <Select
              id={`${id}-effort`}
              value={params.reasoning_effort ?? ""}
              options={[
                { value: "", label: "Default" },
                { value: "low", label: "Low" },
                { value: "medium", label: "Medium" },
                { value: "high", label: "High" },
              ]}
              aria-describedby={`${id}-effort-hint`}
              onChange={(next) =>
                patch({
                  reasoning_effort: (next || null) as ModelParams["reasoning_effort"],
                })
              }
            />
            <span className="field__hint" id={`${id}-effort-hint`}>
              For OpenAI-compatible and LiteLLM models that support it.
            </span>
          </div>
        </div>
      </section>

      <section className="form-section" aria-labelledby={`${id}-fallbacks`}>
        <h3 className="form-section__title" id={`${id}-fallbacks`}>
          Fallback order
        </h3>
        <p className="field__hint">
          Tried from top to bottom when the model is down, rate limited or out of credit. An agent
          that requires a local model only falls back to local providers.
        </p>
        {fallbacks.length > 0 && (
          <ol className="fallback-list">
            {fallbacks.map((providerId, index) => (
              <li key={providerId} className="fallback-list__item">
                <span>
                  {index + 1}. {nameOf(providerId)}
                </span>
                <button
                  type="button"
                  className="icon-btn"
                  disabled={index === 0}
                  aria-label={`Move ${nameOf(providerId)} up`}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp size={15} aria-hidden />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  disabled={index === fallbacks.length - 1}
                  aria-label={`Move ${nameOf(providerId)} down`}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown size={15} aria-hidden />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${nameOf(providerId)}`}
                  onClick={() => onFallbacksChange(fallbacks.filter((x) => x !== providerId))}
                >
                  <X size={15} aria-hidden />
                </button>
              </li>
            ))}
          </ol>
        )}
        {fallbacks.length < MAX_FALLBACKS && available.length > 0 && (
          <div className="field">
            <label className="field__label" htmlFor={`${id}-add`}>
              Add a fallback
            </label>
            <Select
              id={`${id}-add`}
              value=""
              options={[
                { value: "", label: "Choose a provider…" },
                ...available.map((p) => ({
                  value: p.id,
                  label: modelLabel(p.name, p.model),
                })),
              ]}
              onChange={(next) => next && onFallbacksChange([...fallbacks, next])}
            />
          </div>
        )}
        {fallbacks.length === 0 && available.length === 0 && (
          <p className="field__hint">Add another AI provider to use it as a fallback.</p>
        )}
      </section>

      <TryPrompt
        providers={providers}
        providerId={props.providerId}
        instructions={props.instructions}
        params={params}
      />
    </>
  );
}

function TryPrompt({
  providers,
  providerId,
  instructions,
  params,
}: Pick<Props, "providers" | "providerId" | "instructions" | "params">) {
  const id = useId();
  const [chosen, setChosen] = useState("");
  const [prompt, setPrompt] = useState("Introduce yourself in one sentence.");
  const [isRunning, setRunning] = useState(false);
  const [result, setResult] = useState<AgentTestResult | null>(null);
  const target = providerId ?? (chosen || providers[0]?.id);

  const run = async () => {
    if (!target) return;
    setRunning(true);
    setResult(null);
    try {
      setResult(await api.tryAgentSettings({ provider_id: target, prompt, instructions, params }));
    } catch (err) {
      setResult({ ok: false, latency_ms: 0, message: errorMessage(err) });
    } finally {
      setRunning(false);
    }
  };

  return (
    <section className="form-section" aria-labelledby={`${id}-try`}>
      <h3 className="form-section__title" id={`${id}-try`}>
        Try these settings
      </h3>
      {providers.length === 0 ? (
        <p className="field__hint">Add an AI provider to try a prompt.</p>
      ) : (
        <div className="form-grid">
          {!providerId && (
            <div className="field form-grid__full">
              <label className="field__label" htmlFor={`${id}-provider`}>
                Try with
              </label>
              <Select
                id={`${id}-provider`}
                value={target ?? ""}
                options={providers.map((p) => ({
                  value: p.id,
                  label: modelLabel(p.name, p.model),
                }))}
                onChange={setChosen}
              />
            </div>
          )}
          <div className="field form-grid__full">
            <label className="field__label" htmlFor={`${id}-prompt`}>
              Test prompt
            </label>
            <textarea dir="auto"
              id={`${id}-prompt`}
              className="textarea textarea--short"
              value={prompt}
              maxLength={4000}
              onChange={(e) => setPrompt(e.target.value)}
            />
            <span className="field__hint">
              One model call without tools. It counts against the provider’s budget.
            </span>
          </div>
          <div className="form-grid__full">
            <button
              type="button"
              className="btn"
              disabled={isRunning || !prompt.trim()}
              onClick={() => void run()}
            >
              {isRunning ? (
                <Loader2 size={15} className="spin" aria-hidden />
              ) : (
                <Play size={15} aria-hidden />
              )}
              {isRunning ? "Running…" : "Run test prompt"}
            </button>
          </div>
          <div className="form-grid__full" aria-live="polite">
            {result && (
              <div className={`notice ${result.ok ? "notice--ok" : "notice--error"}`}>
                {result.ok ? <CheckCircle2 size={16} aria-hidden /> : <XCircle size={16} aria-hidden />}
                <span className="try-result">
                  {result.message}
                  {result.ok &&
                    `\n\n${result.latency_ms} ms · ${result.input_tokens ?? 0} in, ${result.output_tokens ?? 0} out`}
                </span>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
