import { useState } from "react";
import { CheckCircle2, Gauge, Shuffle, KeyRound, Loader2, Pencil, Plus, Trash2, XCircle, Zap } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { ConnectionTest, Provider, ProviderHealth, ProviderInput } from "../api/types";
import { CapabilitySummary } from "../components/Capabilities";
import { ProviderForm } from "../components/ProviderForm";
import { useResource, type Resource } from "../hooks/useResource";
import { limitsSummary } from "../lib/limits";
import { modelLabel } from "../lib/format";

const HEALTH_POLL_MS = 30_000;
const HEALTH_LABEL: Record<ProviderHealth["status"], string> = {
  unknown: "Not checked yet",
  healthy: "Healthy",
  degraded: "Having problems",
  down: "Down",
};

type Props = {
  providers: Resource<Provider[]>;
  inContainer: boolean;
  litellmAvailable?: boolean;
  onChange: () => void;
};

type FormState = { mode: "closed" } | { mode: "create" } | { mode: "edit"; provider: Provider };

export function ProvidersView({ providers, inContainer, litellmAvailable = false, onChange }: Props) {
  const list = providers.data ?? [];
  const [form, setForm] = useState<FormState>({ mode: "closed" });
  const registry = useResource(api.providerRegistry);
  const health = useResource(api.providerHealth, HEALTH_POLL_MS);
  const isFormOpen = form.mode !== "closed" || (providers.data !== undefined && list.length === 0);

  const save = async (input: ProviderInput) => {
    if (form.mode === "edit") await api.updateProvider(form.provider.id, input);
    else await api.createProvider(input);
    setForm({ mode: "closed" });
    await providers.reload();
    onChange();
  };

  return (
    <div className="page page--providers" data-split={isFormOpen && list.length > 0}>
      <header className="page__header">
        <div>
          <h1 className="page__title">AI providers</h1>
          <p className="page__lede">The models your agent thinks with. Keys stay on this machine.</p>
        </div>
        {!isFormOpen && (
          <button type="button" className="btn btn--primary" onClick={() => setForm({ mode: "create" })}>
            <Plus size={16} aria-hidden /> Add provider
          </button>
        )}
      </header>

      <div className="providers-layout">
      <div className="providers-layout__form">
      {isFormOpen && registry.error && !registry.data && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> Couldn't load the list of known providers: {registry.error}. You can
          still enter one by hand.
        </div>
      )}
      {isFormOpen && registry.loading && !registry.data && <p className="working">Loading known providers…</p>}
      {isFormOpen && (registry.data || registry.error) && (
        <ProviderForm
          key={form.mode === "edit" ? form.provider.id : "new"}
          editing={form.mode === "edit" ? form.provider : null}
          presets={registry.data?.presets ?? []}
          inContainer={inContainer}
          litellmAvailable={litellmAvailable}
          others={list.filter((p) => form.mode !== "edit" || p.id !== form.provider.id)}
          onSubmit={save}
          onCancel={list.length > 0 ? () => setForm({ mode: "closed" }) : undefined}
        />
      )}

      </div>
      <div className="providers-layout__list">
      {providers.error && !providers.data && (
        <LoadError message={providers.error} onRetry={providers.reload} />
      )}
      {providers.loading && !providers.data && <LoadingState label="Loading providers…" />}

      {list.length > 0 && (
        <>
          <h2 className="section-title">Connected</h2>
          <ul className="provider-list">
            {list.map((provider) => (
              <ProviderRow
                key={provider.id}
                provider={provider}
                fallback={list.find((p) => p.id === provider.fallback_provider_id)}
                health={health.data?.find((h) => h.provider_id === provider.id)}
                onEdit={() => setForm({ mode: "edit", provider })}
                onShared={providers.reload}
                onDeleted={async () => {
                  await providers.reload();
                  onChange();
                }}
              />
            ))}
          </ul>
        </>
      )}
      </div>
      </div>
    </div>
  );
}

type RowProps = {
  provider: Provider;
  fallback?: Provider;
  health?: ProviderHealth;
  onEdit: () => void;
  onDeleted: () => Promise<void>;
  onShared: () => void | Promise<void>;
};

function ProviderRow({ provider, fallback, health, onEdit, onDeleted, onShared }: RowProps) {
  const [test, setTest] = useState<ConnectionTest | { error: string } | null>(null);
  const [isTesting, setTesting] = useState(false);

  const runTest = async () => {
    setTesting(true);
    setTest(null);
    try {
      setTest(await api.testProvider(provider.id));
    } catch (err) {
      setTest({ error: errorMessage(err) });
    } finally {
      setTesting(false);
    }
  };

  const toggleSharing = async () => {
    try {
      const current = (await api.projects()).find((project) => project.current);
      if (!current) return;
      const others = (provider.shared_projects ?? []).filter((id) => id !== current.id);
      await api.shareProvider(
        provider.id,
        provider.shared_here ? others : [...others, current.id],
      );
      toast(provider.shared_here ? "Sharing stopped" : "Shared with this project");
      await onShared();
    } catch (err) {
      setTest({ error: errorMessage(err) });
    }
  };

  const remove = async () => {
    const confirmed = await confirmAction({
      message: `Remove “${provider.name}”? Its saved API key is deleted too.`,
      confirmLabel: "Remove provider",
      tone: "danger",
    });
    if (!confirmed) return;
    try {
      await api.deleteProvider(provider.id);
      toast("Provider removed");
      await onDeleted();
    } catch (err) {
      setTest({ error: errorMessage(err) });
    }
  };

  const isOk = test !== null && "ok" in test && test.ok;
  const message = test === null ? null : "error" in test ? test.error : test.message;
  const latency = test && "latency_ms" in test ? ` · ${test.latency_ms} ms` : "";

  return (
    <li className="provider-row">
      <div>
        <div className="provider-row__name">
          {provider.name}
          {health && (
            <span className="health" data-status={health.status} title={health.message || undefined}>
              <span className="health__dot" aria-hidden />
              {health.circuit_open ? "Paused after failures" : HEALTH_LABEL[health.status]}
            </span>
          )}
        </div>
        {health?.message && <p dir="auto" className="field__hint">{health.message}</p>}
        <div className="provider-row__meta">
          {modelLabel(provider.name, provider.model) !== provider.name && (
            <span className="mono">{provider.model}</span>
          )}
          <span dir="auto">{provider.base_url}</span>
          <span>
            <KeyRound size={12} aria-hidden />{" "}
            {provider.has_api_key ? `key ${provider.api_key_hint ?? "saved"}` : "no key"}
          </span>
        </div>
        {provider.capabilities && <CapabilitySummary caps={provider.capabilities} />}
        {limitsSummary(provider.limits) && (
          <p className="field__hint provider-limits">
            <Gauge size={12} aria-hidden /> Limits: {limitsSummary(provider.limits)}
          </p>
        )}
        {fallback && (
          <p className="field__hint provider-limits">
            <Shuffle size={12} aria-hidden /> When it is down or its quota runs out, tasks switch to{" "}
            {fallback.name}
          </p>
        )}
      </div>
      <div className="provider-row__actions">
        <button type="button" className="btn" onClick={runTest} disabled={isTesting}>
          {isTesting ? <Loader2 size={16} className="spin" aria-hidden /> : <Zap size={16} aria-hidden />}
          {isTesting ? "Testing…" : "Test"}
        </button>
        {provider.can_share && (
          <button type="button" className="btn" onClick={() => void toggleSharing()}>
            {provider.shared_here ? "Stop sharing here" : "Share with this project"}
          </button>
        )}
        {provider.can_manage !== false && (
          <>
            <button type="button" className="icon-btn" onClick={onEdit} aria-label={`Edit ${provider.name}`}>
              <Pencil size={16} aria-hidden />
            </button>
            <button type="button" className="icon-btn" onClick={remove} aria-label={`Remove ${provider.name}`}>
              <Trash2 size={16} aria-hidden />
            </button>
          </>
        )}
      </div>
      <div className="provider-row__result" aria-live="polite">
        {message && (
          <div className={`notice ${isOk ? "notice--ok" : "notice--error"}`}>
            {isOk ? <CheckCircle2 size={16} aria-hidden /> : <XCircle size={16} aria-hidden />}
            <span>
              {message}
              {latency}
            </span>
          </div>
        )}
      </div>
    </li>
  );
}
