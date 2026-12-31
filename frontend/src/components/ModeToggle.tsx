import { useId } from "react";
import { Bot, Users } from "lucide-react";
import type { RunMode } from "../api/types";

type Props = { value: RunMode; onChange: (mode: RunMode) => void };

const MODES: { value: RunMode; label: string; hint: string; icon: typeof Bot }[] = [
  { value: "single", label: "Single agent", hint: "Fast. One agent does the task.", icon: Bot },
  {
    value: "team",
    label: "Team",
    hint: "A workflow of agents. Slower, and it checks its own work.",
    icon: Users,
  },
];

/** Segmented radio group: native radios keep arrow-key navigation for free. */
export function ModeToggle({ value, onChange }: Props) {
  const id = useId();
  const current = MODES.find((m) => m.value === value) ?? MODES[0];

  return (
    <fieldset className="segmented" aria-describedby={`${id}-hint`}>
      <legend className="field__label">Agents</legend>
      <div className="segmented__options">
        {MODES.map(({ value: mode, label, icon: Icon }) => (
          <label key={mode} className="segmented__option" data-checked={mode === value}>
            <input
              type="radio"
              name={`${id}-mode`}
              value={mode}
              checked={mode === value}
              onChange={() => onChange(mode)}
            />
            <Icon size={14} aria-hidden /> {label}
          </label>
        ))}
      </div>
      <span dir="auto" className="field__hint" id={`${id}-hint`}>
        {current.hint}
      </span>
    </fieldset>
  );
}
