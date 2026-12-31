import { useId, type ReactNode } from "react";

type Props = {
  isChecked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
  description?: ReactNode;
  isDisabled?: boolean;
};

/** An on/off setting that applies immediately (role="switch"). */
export function Switch({ isChecked, onChange, label, description, isDisabled = false }: Props) {
  const id = useId();
  return (
    <div className="switch-field" data-disabled={isDisabled}>
      <div className="switch-field__text">
        <span dir="auto" className="switch-field__label" id={`${id}-label`}>
          {label}
        </span>
        {description && (
          <span dir="auto" className="field__hint" id={`${id}-desc`}>
            {description}
          </span>
        )}
      </div>
      <button
        type="button"
        role="switch"
        className="switch"
        aria-checked={isChecked}
        aria-labelledby={`${id}-label`}
        aria-describedby={description ? `${id}-desc` : undefined}
        disabled={isDisabled}
        onClick={() => onChange(!isChecked)}
      >
        <span className="switch__thumb" aria-hidden />
      </button>
    </div>
  );
}
