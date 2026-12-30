import { useId } from "react";
import type { Provider } from "../../api/types";
import { routeHref } from "../../hooks/useHashRoute";
import { Select } from "../ui/Select";

type Props = {
  providers: readonly Provider[];
  value: string;
  onChange: (id: string) => void;
};

/** Which AI provider makes tasks from issues. */
export function ProviderChoice({ providers, value, onChange }: Props) {
  const id = useId();
  if (providers.length === 0) {
    return (
      <p className="field__hint">
        <a href={routeHref.providers}>Add an AI provider</a> to make tasks from issues.
      </p>
    );
  }
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        AI provider
      </label>
      <Select
        id={id}
        value={value}
        options={providers.map((p) => ({ value: p.id, label: p.name }))}
        onChange={onChange}
      />
    </div>
  );
}
