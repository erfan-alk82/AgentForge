import { useId, useState, type FormEvent, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";
import { errorMessage } from "../api/client";
import type { Provider, ProviderInput, ProviderKind } from "../api/types";

type Preset = { label: string; kind: ProviderKind; baseUrl: string; model: string; needsKey: boolean };

// Public, documented endpoints. Model names are only placeholders the user can change.
export const PRESETS: Record<string, Preset> = {
  openai: { label: "OpenAI", kind: "openai_compatible", baseUrl: "https://api.openai.com/v1", model: "gpt-4.1-mini", needsKey: true },
  anthropic: { label: "Anthropic", kind: "anthropic", baseUrl: "https://api.anthropic.com", model: "claude-sonnet-5-5", needsKey: true },
  openrouter: { label: "OpenRouter", kind: "openai_compatible", baseUrl: "https://openrouter.ai/api/v1", model: "openai/gpt-4.1-mini", needsKey: true },
  groq: { label: "Groq", kind: "openai_compatible", baseUrl: "https://api.groq.com/openai/v1", model: "llama-3.3-70b-versatile", needsKey: true },
  ollama: { label: "Ollama (local)", kind: "openai_compatible", baseUrl: "http://localhost:11434/v1", model: "qwen2.5-coder:7b", needsKey: false },
  lmstudio: { label: "LM Studio (local)", kind: "openai_compatible", baseUrl: "http://localhost:1234/v1", model: "local-model", needsKey: false },
  litellm: { label: "LiteLLM (Gemini, Bedrock, Mistral, …)", kind: "litellm", baseUrl: "", model: "gemini/gemini-2.0-flash", needsKey: true },
  custom: { label: "Custom OpenAI-compatible", kind: "openai_compatible", baseUrl: "", model: "", needsKey: false },
};

/** Inside Docker, "localhost" is the AgentForge container; host servers are host.docker.internal. */
export function presetBaseUrl(preset: Preset, inContainer: boolean): string {
  return inContainer ? preset.baseUrl.replace("//localhost:", "//host.docker.internal:") : preset.baseUrl;
}

type Props = {
  editing: Provider | null;
  inContainer: boolean;
  /** Whether the server has the optional LiteLLM adapter installed. */
  litellmAvailable?: boolean;
  onSubmit: (input: ProviderInput) => Promise<void>;
  onCancel?: () => void;
};

type Errors = Partial<Record<"name" | "base_url" | "model" | "form", string>>;

export function validate(name: string, baseUrl: string, model: string, kind: ProviderKind): Errors {
  const errors: Errors = {};
  if (!name.trim()) errors.name = "Give this connection a name.";
  // LiteLLM usually needs no base URL: the model name selects the service.
  const isOptional = kind === "litellm" && !baseUrl.trim();
  if (!isOptional && !/^https?:\/\/\S+$/.test(baseUrl.trim())) errors.base_url = "Use a full http:// or https:// URL.";
  if (!model.trim()) errors.model = "Enter the model ID to use.";
  return errors;
}

export function ProviderForm({ editing, inContainer, onSubmit, onCancel, litellmAvailable = true }: Props) {
  const id = useId();
  const [presetKey, setPresetKey] = useState(editing ? "custom" : "openai");
  const preset = PRESETS[presetKey];
  const [name, setName] = useState(editing?.name ?? preset.label);
  const [kind, setKind] = useState<ProviderKind>(editing?.kind ?? preset.kind);
  const [baseUrl, setBaseUrl] = useState(editing?.base_url ?? presetBaseUrl(preset, inContainer));
  const [model, setModel] = useState(editing?.model ?? preset.model);
  const [apiKey, setApiKey] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [isSaving, setSaving] = useState(false);

  const applyPreset = (key: string) => {
    const next = PRESETS[key];
    setPresetKey(key);
    setName(next.label);
    setKind(next.kind);
    setBaseUrl(presetBaseUrl(next, inContainer));
    setModel(next.model);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const found = validate(name, baseUrl, model, kind);
    setErrors(found);
    if (Object.keys(found).length) return;
    setSaving(true);
    try {
      await onSubmit({ name, kind, base_url: baseUrl.trim(), model, api_key: apiKey || null });
    } catch (err) {
      setErrors({ form: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  };

  const keyHint = editing?.has_api_key
    ? `A key ending ${editing.api_key_hint ?? "…"} is saved. Leave empty to keep it.`
    : preset.needsKey
      ? "Stored only in your local AgentForge database. Never sent to the browser again."
      : "Optional for local servers.";

  return (
    <form className="panel stack" onSubmit={handleSubmit} noValidate aria-labelledby={`${id}-title`}>
      <h2 className="panel__title" id={`${id}-title`}>
        {editing ? `Edit ${editing.name}` : "Connect an AI provider"}
      </h2>
      {errors.form && (
        <div className="notice notice--error" role="alert">
          <AlertCircle size={16} aria-hidden /> {errors.form}
        </div>
      )}
      <div className="form-grid">
        {!editing && (
          <Field id={`${id}-preset`} label="Provider" className="form-grid__full">
            <select id={`${id}-preset`} className="select" value={presetKey} onChange={(e) => applyPreset(e.target.value)}>
              {Object.entries(PRESETS).map(([key, p]) => (
                <option key={key} value={key}>{p.label}</option>
              ))}
            </select>
          </Field>
        )}
        <Field id={`${id}-name`} label="Name" error={errors.name}>
          <input id={`${id}-name`} className="input" value={name} onChange={(e) => setName(e.target.value)} aria-invalid={Boolean(errors.name)} aria-describedby={errors.name ? `${id}-name-error` : undefined} />
        </Field>
        <Field id={`${id}-kind`} label="API format">
          <select id={`${id}-kind`} className="select" value={kind} onChange={(e) => setKind(e.target.value as ProviderKind)}>
            <option value="openai_compatible">OpenAI-compatible</option>
            <option value="anthropic">Anthropic Messages</option>
            <option value="litellm">LiteLLM (any provider)</option>
          </select>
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
          <input id={`${id}-url`} className="input mono" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://api.example.com/v1" inputMode="url" autoComplete="off" spellCheck={false} aria-invalid={Boolean(errors.base_url)} aria-describedby={errors.base_url ? `${id}-url-error` : undefined} />
        </Field>
        <Field
          id={`${id}-model`}
          label="Model"
          hint={kind === "litellm" ? "provider/model, e.g. gemini/gemini-2.0-flash, mistral/mistral-large-latest" : undefined}
          error={errors.model}
        >
          <input id={`${id}-model`} className="input mono" value={model} onChange={(e) => setModel(e.target.value)} autoComplete="off" spellCheck={false} aria-invalid={Boolean(errors.model)} aria-describedby={errors.model ? `${id}-model-error` : undefined} />
        </Field>
        <Field id={`${id}-key`} label="API key" hint={keyHint}>
          <input id={`${id}-key`} className="input mono" type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} autoComplete="off" spellCheck={false} aria-describedby={`${id}-key-hint`} />
        </Field>
      </div>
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
