import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { PasswordInput } from "./ui/PasswordInput";
import { Select } from "./ui/Select";
import type {
  ModelCapabilities,
  Provider,
  ProviderCapabilities,
  ProviderInput,
  ProviderKind,
  ProviderPreset,
} from "../api/types";
import { parseLimits, toLimitsDraft, type LimitsDraft } from "../lib/limits";
import { CapabilitySummary, mergeCapabilities } from "./Capabilities";
import { ProviderLimitsFields } from "./ProviderLimitsFields";
import { modelLabel } from "../lib/format";

const RESOLVE_DELAY_MS = 300;
const CUSTOM_KEY = "custom";

/** Inside Docker, "localhost" is the AgentForge container; host servers are host.docker.internal. */
export function presetBaseUrl(preset: Pick<ProviderPreset, "base_url">, inContainer: boolean): string {
  return inContainer ? preset.base_url.replace("//localhost:", "//host.docker.internal:") : preset.base_url;
}

type Props = {
  editing: Provider | null;
  /** Known providers from the registry (GET /providers/registry). */
  presets: ProviderPreset[];
  inContainer: boolean;
  /** Whether the server has the optional LiteLLM adapter installed. */
  litellmAvailable?: boolean;
  /** Other providers, offered as the fallback when this one's quota runs out. */
  others?: Provider[];
  onSubmit: (input: ProviderInput) => Promise<void>;
  onCancel?: () => void;
};

type Errors = Partial<Record<"name" | "base_url" | "model" | "capabilities" | "limits" | "form", string>>;
type Flag = "" | "yes" | "no";

const CAPABILITY_FLAGS: { value: Flag; label: string }[] = [
  { value: "", label: "Built-in / unknown" },
  { value: "yes", label: "Supported" },
  { value: "no", label: "Not supported" },
];

/** Form text for the user's own capability values; "" means "use the built-in value". */
export type CapabilityDraft = {
  context_window: string;
  tool_calling: Flag;
  vision: Flag;
  input_price: string;
  output_price: string;
};

export const EMPTY_DRAFT: CapabilityDraft = {
  context_window: "",
  tool_calling: "",
  vision: "",
  input_price: "",
  output_price: "",
};

export function toDraft(saved: ModelCapabilities | undefined): CapabilityDraft {
  if (!saved) return EMPTY_DRAFT;
  const flag = (v: boolean | null): Flag => (v === null ? "" : v ? "yes" : "no");
  const text = (v: number | null) => (v === null ? "" : String(v));
  return {
    context_window: text(saved.context_window),
    tool_calling: flag(saved.tool_calling),
    vision: flag(saved.vision),
    input_price: text(saved.input_price),
    output_price: text(saved.output_price),
  };
}

/** The draft as API values, or an error message. */
export function parseCapabilities(draft: CapabilityDraft): Partial<ModelCapabilities> | string {
  const flag = (v: Flag) => (v === "" ? null : v === "yes");
  const number = (v: string) => (v.trim() === "" ? null : Number(v));
  const context = number(draft.context_window);
  const input = number(draft.input_price);
  const output = number(draft.output_price);
  if (context !== null && (!Number.isInteger(context) || context < 1)) {
    return "Context window is a whole number of tokens.";
  }
  for (const price of [input, output]) {
    if (price !== null && (!Number.isFinite(price) || price < 0)) {
      return "Prices are dollars per million tokens, 0 or more.";
    }
  }
  return {
    context_window: context,
    tool_calling: flag(draft.tool_calling),
    vision: flag(draft.vision),
    input_price: input,
    output_price: output,
  };
}

export function validate(name: string, baseUrl: string, model: string, kind: ProviderKind): Errors {
  const errors: Errors = {};
  if (!name.trim()) errors.name = "Give this connection a name.";
  // LiteLLM usually needs no base URL: the model name selects the service.
  const isOptional = kind === "litellm" && !baseUrl.trim();
  if (!isOptional && !/^https?:\/\/\S+$/.test(baseUrl.trim())) errors.base_url = "Use a full http:// or https:// URL.";
  if (!model.trim()) errors.model = "Enter the model ID to use.";
  return errors;
}

/** What the registry knows about this kind/URL/model, asked again shortly after typing stops. */
function useResolvedCapabilities(kind: ProviderKind, baseUrl: string, model: string) {
  const [resolved, setResolved] = useState<ProviderCapabilities | null>(null);
  useEffect(() => {
    if (!model.trim()) return;
    let isCurrent = true;
    const timer = window.setTimeout(() => {
      api
        .resolveCapabilities(kind, baseUrl.trim(), model.trim())
        .then((caps) => isCurrent && setResolved(caps))
        .catch(() => isCurrent && setResolved(null));
    }, RESOLVE_DELAY_MS);
    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [kind, baseUrl, model]);
  return model.trim() ? resolved : null;
}

export function ProviderForm({ editing, presets, inContainer, onSubmit, onCancel, litellmAvailable = true, others = [] }: Props) {
  const id = useId();
  const first = presets[0];
  const [presetKey, setPresetKey] = useState(editing ? CUSTOM_KEY : (first?.key ?? CUSTOM_KEY));
  const preset = presets.find((p) => p.key === presetKey);
  const [name, setName] = useState(editing?.name ?? first?.label ?? "");
  const [kind, setKind] = useState<ProviderKind>(editing?.kind ?? first?.kind ?? "openai_compatible");
  const [baseUrl, setBaseUrl] = useState(editing?.base_url ?? (first ? presetBaseUrl(first, inContainer) : ""));
  const [model, setModel] = useState(editing?.model ?? first?.default_model ?? "");
  const [apiKey, setApiKey] = useState("");
  const [draft, setDraft] = useState<CapabilityDraft>(() => toDraft(editing?.overrides));
  const [limitsDraft, setLimitsDraft] = useState<LimitsDraft>(() => toLimitsDraft(editing?.limits));
  const [fallbackId, setFallbackId] = useState(editing?.fallback_provider_id ?? "");
  const [errors, setErrors] = useState<Errors>({});
  const [isSaving, setSaving] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const shouldFocusError = useRef(false);
  // After a failed submit, go to the first field to fix, or else to the message.
  useEffect(() => {
    if (!shouldFocusError.current) return;
    shouldFocusError.current = false;
    const form = formRef.current;
    const target =
      form?.querySelector<HTMLElement>('[aria-invalid="true"]') ??
      form?.querySelector<HTMLElement>('[role="alert"]');
    target?.focus();
  }, [errors]);
  const clearError = (field: keyof Errors) =>
    setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));
  const resolved = useResolvedCapabilities(kind, baseUrl, model);
  const parsed = parseCapabilities(draft);
  const shown = resolved && typeof parsed !== "string" ? mergeCapabilities(resolved, parsed) : resolved;
  const hasOwnValues = Object.values(draft).some(Boolean);

  const applyPreset = (key: string) => {
    const next = presets.find((p) => p.key === key);
    if (!next) return;
    setPresetKey(key);
    setName(next.label);
    setKind(next.kind);
    setBaseUrl(presetBaseUrl(next, inContainer));
    setModel(next.default_model);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const found = validate(name, baseUrl, model, kind);
    if (typeof parsed === "string") found.capabilities = parsed;
    const limits = parseLimits(limitsDraft);
    if (typeof limits === "string") found.limits = limits;
    shouldFocusError.current = Object.keys(found).length > 0;
    setErrors(found);
    if (Object.keys(found).length || typeof parsed === "string" || typeof limits === "string") return;
    setSaving(true);
    try {
      await onSubmit({ name, kind, base_url: baseUrl.trim(), model, api_key: apiKey || null, capabilities: parsed, limits, fallback_provider_id: fallbackId || null });
    } catch (err) {
      shouldFocusError.current = true;
      setErrors({ form: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  };

  const keyHint = editing?.has_api_key
    ? `A key ending ${editing.api_key_hint ?? "…"} is saved. Leave empty to keep it.`
    : preset?.needs_key
      ? "Stored only in your local AgentForge database. Never sent to the browser again."
      : "Optional for local servers.";

  const setFlag = (key: "tool_calling" | "vision", value: string) =>
    setDraft((d) => ({ ...d, [key]: value as Flag }));
  const setText = (key: "context_window" | "input_price" | "output_price", value: string) =>
    setDraft((d) => ({ ...d, [key]: value }));

  return (
    <form ref={formRef} className="panel stack" onSubmit={handleSubmit} noValidate aria-labelledby={`${id}-title`}>
      <h2 className="panel__title" id={`${id}-title`}>
        {editing ? `Edit ${editing.name}` : "Connect an AI provider"}
      </h2>
      {errors.form && (
        <div className="notice notice--error" role="alert" tabIndex={-1}>
          <AlertCircle size={16} aria-hidden /> {errors.form}
        </div>
      )}
      <div className="form-grid">
        {!editing && presets.length > 0 && (
          <Field id={`${id}-preset`} label="Provider" className="form-grid__full">
            <Select
              id={`${id}-preset`}
              value={presetKey}
              options={presets.map((p) => ({ value: p.key, label: p.label }))}
              onChange={applyPreset}
            />
          </Field>
        )}
        <Field id={`${id}-name`} label="Name" error={errors.name}>
          <input dir="auto" id={`${id}-name`} className="input" value={name} onChange={(e) => { setName(e.target.value); clearError("name"); }} aria-invalid={Boolean(errors.name)} aria-describedby={errors.name ? `${id}-name-error` : undefined} />
        </Field>
        <Field id={`${id}-kind`} label="API format">
          <Select
            id={`${id}-kind`}
            value={kind}
            options={[
              { value: "openai_compatible", label: "OpenAI-compatible" },
              { value: "anthropic", label: "Anthropic Messages" },
              { value: "litellm", label: "LiteLLM (any provider)" },
            ]}
            onChange={(next) => setKind(next as ProviderKind)}
          />
        </Field>
        {kind === "litellm" && !litellmAvailable && (
          <div className="notice notice--error form-grid__full" role="alert">
            <AlertCircle size={16} aria-hidden /> LiteLLM is not installed on the server. In
            backend/, run <code>uv sync --group litellm</code> and restart AgentForge.
          </div>
        )}
        <Field
          id={`${id}-url`}
          label={kind === "litellm" ? "Base URL (optional)" : "Base URL"}
          hint={kind === "litellm" ? "Only for a proxy or self-hosted endpoint." : undefined}
          error={errors.base_url}
          className="form-grid__full"
        >
          <input id={`${id}-url`} className="input mono" value={baseUrl} onChange={(e) => { setBaseUrl(e.target.value); clearError("base_url"); }} placeholder="https://api.example.com/v1" inputMode="url" autoComplete="off" spellCheck={false} aria-invalid={Boolean(errors.base_url)} aria-describedby={errors.base_url ? `${id}-url-error` : kind === "litellm" ? `${id}-url-hint` : undefined} />
        </Field>
        <Field
          id={`${id}-model`}
          label="Model"
          hint={kind === "litellm" ? "provider/model, e.g. gemini/gemini-2.0-flash, mistral/mistral-large-latest" : undefined}
          error={errors.model}
        >
          <input dir="auto" id={`${id}-model`} className="input mono" value={model} onChange={(e) => { setModel(e.target.value); clearError("model"); }} autoComplete="off" spellCheck={false} aria-invalid={Boolean(errors.model)} aria-describedby={errors.model ? `${id}-model-error` : kind === "litellm" ? `${id}-model-hint` : undefined} />
        </Field>
        <Field id={`${id}-key`} label="API key" hint={keyHint}>
          <PasswordInput id={`${id}-key`} className="input mono" value={apiKey} onChange={(e) => setApiKey(e.target.value)} autoComplete="off" spellCheck={false} aria-describedby={`${id}-key-hint`} />
        </Field>
      </div>

      <section className="caps-panel" aria-labelledby={`${id}-caps`}>
        <h3 className="caps-panel__title" id={`${id}-caps`}>What this model can do</h3>
        {shown ? (
          <CapabilitySummary caps={shown} />
        ) : (
          <p className="field__hint">Enter a model to see what AgentForge knows about it.</p>
        )}
        <details className="caps-panel__edit" open={hasOwnValues || Boolean(errors.capabilities) || undefined}>
          <summary>Set your own values</summary>
          <div className="caps-panel__fields">
            <p className="field__hint">
              Leave a field empty to use the built-in value. Useful for local or new models the
              registry doesn't know. Prices are dollars per million tokens.
            </p>
            {errors.capabilities && <p className="field__error" role="alert" tabIndex={-1}>{errors.capabilities}</p>}
            <div className="form-grid">
              <Field id={`${id}-tools`} label="Tool calling">
                <Select
                  id={`${id}-tools`}
                  value={draft.tool_calling}
                  options={CAPABILITY_FLAGS}
                  onChange={(next) => setFlag("tool_calling", next)}
                />
              </Field>
              <Field id={`${id}-vision`} label="Images (vision)">
                <Select
                  id={`${id}-vision`}
                  value={draft.vision}
                  options={CAPABILITY_FLAGS}
                  onChange={(next) => setFlag("vision", next)}
                />
              </Field>
              <Field id={`${id}-ctx`} label="Context window (tokens)">
                <input dir="auto" id={`${id}-ctx`} className="input mono" inputMode="numeric" value={draft.context_window} placeholder="e.g. 32768" onChange={(e) => setText("context_window", e.target.value)} />
              </Field>
              <Field id={`${id}-in`} label="Input price ($ / 1M tokens)">
                <input dir="auto" id={`${id}-in`} className="input mono" inputMode="decimal" value={draft.input_price} onChange={(e) => setText("input_price", e.target.value)} />
              </Field>
              <Field id={`${id}-out`} label="Output price ($ / 1M tokens)">
                <input dir="auto" id={`${id}-out`} className="input mono" inputMode="decimal" value={draft.output_price} onChange={(e) => setText("output_price", e.target.value)} />
              </Field>
            </div>
          </div>
        </details>
      </section>

      <ProviderLimitsFields
        draft={limitsDraft}
        onChange={setLimitsDraft}
        error={errors.limits}
        isPriced={Boolean(shown && shown.input_price !== null && shown.output_price !== null)}
      />

      {others.length > 0 && (
        <Field
          id={`${id}-fallback`}
          label="When its quota runs out, switch to"
          hint="For tasks: used after a quota, credit or rate-limit error, or a used-up budget. Free tiers can change or end at any time."
        >
          <Select
            id={`${id}-fallback`}
            value={fallbackId}
            options={[
              { value: "", label: "Nothing (the task stops)" },
              ...others.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) })),
            ]}
            onChange={setFallbackId}
          />
        </Field>
      )}

      <div className="form-actions">
        <button type="submit" className="btn btn--primary" disabled={isSaving}>
          {isSaving ? "Saving…" : editing ? "Save changes" : "Save provider"}
        </button>
        {onCancel && (
          <button type="button" className="btn btn--ghost" onClick={onCancel}>Cancel</button>
        )}
      </div>
    </form>
  );
}

type FieldProps = { id: string; label: string; hint?: string; error?: string; className?: string; children: ReactNode };

function Field({ id, label, hint, error, className, children }: FieldProps) {
  return (
    <div className={`field ${className ?? ""}`}>
      <label className="field__label" htmlFor={id}>{label}</label>
      {children}
      {hint && <span className="field__hint" id={`${id}-hint`}>{hint}</span>}
      {error && <span className="field__error" id={`${id}-error`}>{error}</span>}
    </div>
  );
}
