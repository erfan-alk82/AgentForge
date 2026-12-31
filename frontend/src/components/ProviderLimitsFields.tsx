import { useId } from "react";
import { hasLimits, LIMIT_FIELDS, parseLimits, type LimitsDraft } from "../lib/limits";

type Props = {
  draft: LimitsDraft;
  onChange: (next: LimitsDraft) => void;
  error?: string;
  /** Whether the model's prices are known; cost budgets need them. */
  isPriced: boolean;
};

/** Budgets and request rate for one provider, inside the provider form. */
export function ProviderLimitsFields({ draft, onChange, error, isPriced }: Props) {
  const id = useId();
  const parsed = parseLimits(draft);
  const isOpen = typeof parsed === "string" || hasLimits(parsed);

  return (
    <section className="caps-panel" aria-labelledby={`${id}-title`}>
      <h3 className="caps-panel__title" id={`${id}-title`}>
        Budgets and rate limit
      </h3>
      <details className="caps-panel__edit" open={isOpen || undefined}>
        <summary>Set limits</summary>
        <div className="caps-panel__fields">
          <p className="field__hint">
            Leave a field empty for no limit. A task stops with a clear message once a budget is used
            up; one model call can go a little past it. Usage shows on the Monitoring page.
          </p>
          {!isPriced && (
            <p className="field__hint">
              This model&apos;s prices aren&apos;t known, so cost budgets can&apos;t be counted. Set
              prices under Set your own values, or use token budgets.
            </p>
          )}
          {error && (
            <p dir="auto" className="field__error" role="alert" tabIndex={-1}>
              {error}
            </p>
          )}
          <div className="form-grid">
            {LIMIT_FIELDS.map(({ key, label, hint, whole }) => (
              <div className="field" key={key}>
                <label dir="auto" className="field__label" htmlFor={`${id}-${key}`}>
                  {label}
                </label>
                <input
                  id={`${id}-${key}`}
                  className="input mono"
                  inputMode={whole ? "numeric" : "decimal"}
                  placeholder="No limit"
                  value={draft[key]}
                  aria-describedby={`${id}-${key}-hint`}
                  onChange={(e) => onChange({ ...draft, [key]: e.target.value })}
                />
                <span dir="auto" className="field__hint" id={`${id}-${key}-hint`}>
                  {hint}
                </span>
              </div>
            ))}
          </div>
        </div>
      </details>
    </section>
  );
}
