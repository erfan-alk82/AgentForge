import { useId } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { Select } from "./ui/Select";

/** Choose your own connected device to do the file work. Hidden when you have none. */
export function RunnerPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (id: string) => void;
}) {
  const id = useId();
  const runners = useResource(api.runners, 10_000);
  const mine = Array.isArray(runners.data)
    ? runners.data.filter((runner) => runner.mine && runner.online)
    : [];
  if (mine.length === 0) return null;

  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        Device
      </label>
      <Select
        id={id}
        value={value}
        options={[
          { value: "", label: "The server" },
          ...mine.map((runner) => ({ value: runner.id, label: runner.name })),
        ]}
        onChange={onChange}
        placeholder="The server"
      />
      {value && (
        <span className="field__hint">
          Files and commands run on that device. Every change asks you first.
        </span>
      )}
    </div>
  );
}
