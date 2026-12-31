import { AlertTriangle } from "lucide-react";
import type { ModelCapabilities, ProviderCapabilities } from "../api/types";

const SMALL_CONTEXT_TOKENS = 32_000;
const NO_TOOLS =
  "This model does not support tool calling: agents can't read files, edit or run commands with it. Use it for chat only.";

/** 1_000_000 → "1M", 131_072 → "131K". */
export function formatTokens(tokens: number): string {
  if (tokens >= 1_000_000) return `${Number((tokens / 1_000_000).toFixed(1))}M`;
  if (tokens >= 1_000) return `${Math.round(tokens / 1_000)}K`;
  return String(tokens);
}

function dollars(value: number): string {
  return `$${Number(value.toFixed(3))}`;
}

/** "$2 in · $10 out per 1M tokens", "No API cost (local)", or null when unknown. */
export function formatPrice(caps: ProviderCapabilities): string | null {
  const { input_price: input, output_price: output } = caps;
  if (input === null || output === null) return null;
  if (caps.local && input === 0 && output === 0) return "No API cost (local)";
  return `${dollars(input)} in · ${dollars(output)} out per 1M tokens`;
}

function warningsFor(caps: ModelCapabilities): string[] {
  const warnings: string[] = [];
  if (caps.tool_calling === false) warnings.push(NO_TOOLS);
  if (caps.context_window !== null && caps.context_window < SMALL_CONTEXT_TOKENS) {
    warnings.push(
      `Small context window (${caps.context_window.toLocaleString()} tokens): long tasks may not fit.`,
    );
  }
  return warnings;
}

/** The user's values (non-null) win over what the registry resolved. */
export function mergeCapabilities(
  resolved: ProviderCapabilities,
  overrides: Partial<ModelCapabilities>,
): ProviderCapabilities {
  const merged: ProviderCapabilities = { ...resolved, sources: { ...resolved.sources } };
  const target = merged as unknown as Record<string, unknown>;
  for (const [key, value] of Object.entries(overrides)) {
    if (value === null || value === undefined) continue;
    target[key] = value;
    merged.sources[key] = "override";
  }
  return { ...merged, warnings: warningsFor(merged) };
}

type Props = { caps: ProviderCapabilities; showWarnings?: boolean };

/** Compact facts about a model: tools, vision, context, price; unknowns are said plainly. */
export function CapabilitySummary({ caps, showWarnings = true }: Props) {
  const price = formatPrice(caps);
  const toolsClass =
    caps.tool_calling === false ? "tag tag--danger" : caps.tool_calling ? "tag tag--accent" : "tag";
  const toolsLabel =
    caps.tool_calling === null
      ? "Tool calling unknown"
      : caps.tool_calling
        ? "Tool calling"
        : "No tool calling";
  const context =
    caps.context_window === null
      ? "Context unknown"
      : `${formatTokens(caps.context_window)} context`;
  return (
    <div className="caps">
      <ul className="caps__list" aria-label="Model capabilities">
        <li dir="auto" className={toolsClass}>{toolsLabel}</li>
        {caps.vision !== null && <li className="tag">{caps.vision ? "Vision" : "No vision"}</li>}
        <li dir="auto" className="tag">{context}</li>
        <li className="tag">{price ?? "Price unknown"}</li>
        {caps.local && <li className="tag">Runs locally</li>}
      </ul>
      {caps.prices_as_of && price && (
        <p className="field__hint">
          List price as of {caps.prices_as_of}
          {caps.pricing_url && (
            <>
              {" · "}
              <a href={caps.pricing_url} target="_blank" rel="noopener noreferrer">
                check current prices
              </a>
            </>
          )}
          {caps.note && ` · ${caps.note}`}
        </p>
      )}
      {showWarnings &&
        caps.warnings.map((w) => (
          <p key={w} className="perm__warning" role="note">
            <AlertTriangle size={14} aria-hidden /> {w}
          </p>
        ))}
    </div>
  );
}
