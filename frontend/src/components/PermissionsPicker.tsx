import { useId } from "react";
import { AlertTriangle, FilePen, GitPullRequest, Terminal } from "lucide-react";
import type { PermissionMode, Permissions } from "../api/types";

type Kind = keyof Permissions;

const KINDS: { kind: Kind; label: string; tools: string; Icon: typeof Terminal }[] = [
  { kind: "files", label: "File changes", tools: "write_file, edit_file", Icon: FilePen },
  { kind: "commands", label: "Shell commands", tools: "run_command", Icon: Terminal },
  {
    kind: "github",
    label: "GitHub actions",
    tools: "push, issues, pull requests",
    Icon: GitPullRequest,
  },
];

const MODES: { mode: PermissionMode; label: string; hint: string }[] = [
  { mode: "ask", label: "Ask", hint: "Wait for my approval each time" },
  { mode: "auto", label: "Auto", hint: "Run eligible actions without asking" },
  { mode: "off", label: "Off", hint: "Agents cannot do this" },
];

export function permissionSummary(p: Permissions): string {
  return `files ${p.files} · commands ${p.commands} · GitHub ${p.github}`;
}

type Props = {
  value: Permissions;
  onChange: (next: Permissions) => void;
  isCompact?: boolean;
};

/** Ask / Auto / Off for each kind of action that changes something. Reading is always allowed. */
export function PermissionsPicker({ value, onChange, isCompact = false }: Props) {
  const id = useId();
  return (
    <div className="perm" data-compact={isCompact}>
      {KINDS.map(({ kind, label, tools, Icon }) => (
        <fieldset key={kind} className="perm__row">
          <legend className="perm__label">
            <Icon size={14} aria-hidden /> {label}
            {!isCompact && <span className="perm__tools mono">{tools}</span>}
          </legend>
          <div className="perm__modes">
            {MODES.map(({ mode, label: modeLabel, hint }) => (
              <label
                key={mode}
                className="perm__mode"
                data-mode={mode}
                data-checked={value[kind] === mode}
                title={hint}
              >
                <input
                  type="radio"
                  name={`${id}-${kind}`}
                  value={mode}
                  checked={value[kind] === mode}
                  onChange={() => onChange({ ...value, [kind]: mode })}
                />
                {modeLabel}
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      {value.commands === "auto" && (
        <p className="perm__warning" role="note">
          <AlertTriangle size={14} aria-hidden /> Familiar commands inside the workspace run without
          asking; others, such as deletions or installs, still ask. This is not a sandbox.
        </p>
      )}
      <p className="field__hint">
        Reading and searching are always allowed. Planners and reviewers never change anything.
      </p>
    </div>
  );
}
