import { Gauge } from "lucide-react";
import type { Budgets, ProviderBudget } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { formatTokens, modelLabel } from "../lib/format";
import { dailyMeters, formatAmount, hasLimits, type Meter } from "../lib/limits";

const WARN_SHARE = 0.75;

function meterLevel(share: number): "ok" | "warn" | "critical" {
  if (share >= 1) return "critical";
  return share >= WARN_SHARE ? "warn" : "ok";
}

const LEVEL_LABEL = { ok: "", warn: "Close", critical: "Used up" };

/** Today's usage per provider against its daily budgets (Monitoring page). */
export function BudgetsPanel({ data }: { data: Budgets }) {
  const used = data.providers.filter((p) => p.today.requests > 0 || hasLimits(p.limits));
  return (
    <section className="panel stack" aria-labelledby="budgets-title">
      <div>
        <h2 className="panel__title" id="budgets-title">
          Budgets today
        </h2>
        <p className="field__hint">
          UTC day {data.day}. Set limits per provider on the{" "}
          <a href={routeHref.providers}>AI providers</a> page.
        </p>
      </div>
      {used.length === 0 ? (
        <p className="field__hint">No model calls today and no budgets set.</p>
      ) : (
        <ul className="budget-list">
          {used.map((provider) => (
            <BudgetRow key={provider.provider_id} provider={provider} />
          ))}
        </ul>
      )}
    </section>
  );
}

function BudgetRow({ provider }: { provider: ProviderBudget }) {
  const { today, limits } = provider;
  const meters = dailyMeters(limits, today);
  const other = [
    limits.requests_per_minute && `${limits.requests_per_minute} requests/min`,
    limits.tokens_per_run && `${formatTokens(limits.tokens_per_run)} tokens per task`,
    limits.cost_per_run && `$${limits.cost_per_run} per task`,
  ].filter(Boolean);
  return (
    <li className="budget">
      <div className="budget__head">
        <span className="budget__name">
          <Gauge size={14} aria-hidden />
          <span dir="auto">{modelLabel(provider.name, provider.model)}</span>
        </span>
        <span className="field__hint">
          {today.requests} {today.requests === 1 ? "call" : "calls"} ·{" "}
          {formatTokens(today.input_tokens + today.output_tokens)} tokens
          {provider.priced ? ` · ${formatAmount(today.cost, "USD")}` : " · cost unknown"}
        </span>
      </div>
      {meters.map((meter) => (
        <BudgetMeter key={meter.label} meter={meter} name={provider.name} />
      ))}
      {other.length > 0 && <p className="field__hint">Also limited to {other.join(" · ")}.</p>}
    </li>
  );
}

function BudgetMeter({ meter, name }: { meter: Meter; name: string }) {
  const level = meterLevel(meter.share);
  const percent = Math.round(meter.share * 100);
  return (
    <div className="meter" data-level={level}>
      <div className="meter__head">
        <span dir="auto" className="meter__label">{meter.label}</span>
        <span className="meter__value">
          {formatAmount(meter.used, meter.unit)} of {formatAmount(meter.limit, meter.unit)}{" "}
          {LEVEL_LABEL[level] && <span dir="auto" className="meter__state">{LEVEL_LABEL[level]}</span>}
        </span>
      </div>
      <div
        className="meter__track"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label={`${name}: ${meter.label.toLowerCase()}`}
      >
        <span className="meter__fill" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}
