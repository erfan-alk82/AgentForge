import { useId, useState } from "react";
import type { ModelRequirements } from "../api/types";
import { CONTEXT_CHOICES, parsePrice } from "../lib/requirements";
import { Select } from "./ui/Select";

type Props = {
  value: ModelRequirements;
  onChange: (next: ModelRequirements) => void;
  /** Reports whether the fields hold something that can't be saved. */
  onValidityChange: (isValid: boolean) => void;
};

/** What the agent needs from a model; the run picks a provider that meets all of it. */
export function ModelRequirementsFields({ value, onChange, onValidityChange }: Props) {
  const id = useId();
  const [priceText, setPriceText] = useState(
    value.max_input_price === null ? "" : String(value.max_input_price),
  );
  const isPriceInvalid = parsePrice(priceText) === undefined;

  const changePrice = (text: string) => {
    setPriceText(text);
    const price = parsePrice(text);
    onValidityChange(price !== undefined);
    if (price !== undefined) onChange({ ...value, max_input_price: price });
  };

  return (
    <fieldset className="requirements form-grid__full">
      <legend className="field__label">Requirements</legend>
      <div className="check-list">
        <label className="check">
          <input
            type="checkbox"
            checked={value.tool_calling}
            onChange={(e) => onChange({ ...value, tool_calling: e.target.checked })}
          />
          <span className="check__label">Tool calling</span>
          <span className="check__hint">Needed to read, edit and run things in the workspace.</span>
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={value.local_only}
            onChange={(e) => onChange({ ...value, local_only: e.target.checked })}
          />
          <span className="check__label">Local only</span>
          <span className="check__hint">Code and prompts never leave this machine.</span>
        </label>
      </div>
      <div className="form-grid">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-context`}>
            Context window
          </label>
          <Select
            id={`${id}-context`}
            value={value.min_context == null ? "" : String(value.min_context)}
            options={CONTEXT_CHOICES.map((choice) => ({
              value: choice.value === null ? "" : String(choice.value),
              label: choice.label,
            }))}
            onChange={(next) =>
              onChange({ ...value, min_context: next ? Number(next) : null })
            }
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-price`}>
            Max input price <span className="field__hint">· USD per 1M tokens</span>
          </label>
          <input dir="auto"
            id={`${id}-price`}
            className="input"
            inputMode="decimal"
            placeholder="Any price"
            value={priceText}
            aria-invalid={isPriceInvalid || undefined}
            aria-describedby={isPriceInvalid ? `${id}-price-error` : undefined}
            onChange={(e) => changePrice(e.target.value)}
          />
          {isPriceInvalid && (
            <span className="field__error" id={`${id}-price-error`}>
              Enter a price from 0 to 1000, or leave it empty.
            </span>
          )}
        </div>
      </div>
      <p className="field__hint">
        Each run uses the task&apos;s model if it qualifies, otherwise the cheapest provider that does.
        Unknown values don&apos;t count: set them on the provider. The choice shows in the timeline.
      </p>
    </fieldset>
  );
}
