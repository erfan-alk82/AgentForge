import { useId, useState } from "react";

type Range = { min: number; max: number };

/** What is wrong with a whole number typed into a field, or null. */
export function numberProblem(value: number | null, { min, max }: Range): string | null {
  const isValid = value !== null && Number.isInteger(value) && value >= min && value <= max;
  return isValid ? null : `Enter a whole number from ${min} to ${max}.`;
}

type Props = Range & {
  label: string;
  /** null while the field is empty; an empty field never turns into a 0. */
  value: number | null;
  onChange: (value: number | null) => void;
  hint?: string;
  isOptional?: boolean;
  isDisabled?: boolean;
};

/** A whole number within limits, with its own message once the person has left the field. */
export function NumberField({
  label,
  value,
  onChange,
  min,
  max,
  hint,
  isOptional = false,
  isDisabled = false,
}: Props) {
  const id = useId();
  const [wasLeft, setLeft] = useState(false);
  const isFine = isOptional && value === null;
  const problem = wasLeft && !isFine ? numberProblem(value, { min, max }) : null;
  return (
    <div className="field number-field">
      <label dir="auto" className="field__label" htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className="input"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        disabled={isDisabled}
        value={value ?? ""}
        aria-invalid={Boolean(problem)}
        aria-describedby={problem || hint ? `${id}-note` : undefined}
        onBlur={() => setLeft(true)}
        onChange={(event) =>
          onChange(event.target.value === "" ? null : Number(event.target.value))
        }
      />
      {(problem || hint) && (
        <span dir="auto"
          id={`${id}-note`}
          className={problem ? "field__error" : "field__hint"}
          role={problem ? "alert" : undefined}
        >
          {problem ?? hint}
        </span>
      )}
    </div>
  );
}
