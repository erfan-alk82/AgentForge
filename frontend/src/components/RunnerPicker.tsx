import { api } from "../api/client";
import { useResource } from "../hooks/useResource";

/** Choose your own connected device to do the file work. Hidden when you have none. */
export function RunnerPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (id: string) => void;
}) {
  const runners = useResource(api.runners, 10_000);
  const mine = Array.isArray(runners.data)
    ? runners.data.filter((runner) => runner.mine && runner.online)
    : [];
  if (mine.length === 0) return null;

  return (
    <label className="field">
      <span className="field__label">Device</span>
      <select className="input" value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">The server</option>
        {mine.map((runner) => (
          <option key={runner.id} value={runner.id}>
            {runner.name}
          </option>
        ))}
      </select>
      {value && (
        <span className="field__hint">
          Files and commands run on that device. Every change asks you first.
        </span>
      )}
    </label>
  );
}
