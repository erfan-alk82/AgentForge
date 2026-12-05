import { useId, useState } from "react";
import { FolderOpen } from "lucide-react";
import { api } from "../api/client";
import type { Workspace } from "../api/types";
import { FolderBrowser } from "./FolderBrowser";

type Props = {
  workspaces: readonly Workspace[];
  value: string;
  onChange: (workspaceId: string) => void;
  onCreated: (workspace: Workspace) => void;
};

/** Pick a saved workspace, or add a new one by browsing to a folder. */
export function WorkspacePicker({ workspaces, value, onChange, onCreated }: Props) {
  const id = useId();
  const [isBrowsing, setBrowsing] = useState(false);
  const selected = workspaces.find((w) => w.id === value);

  const add = async (path: string, name: string, create: boolean) => {
    const existing = workspaces.find((w) => w.path === path);
    const workspace =
      existing ?? (await api.createWorkspace({ name, path, create_folder: create }));
    if (!existing) onCreated(workspace);
    onChange(workspace.id);
    setBrowsing(false);
  };

  return (
    <div className="field">
      <label className="field__label" htmlFor={`${id}-ws`}>
        Workspace
      </label>
      <div className="picker">
        <select
          id={`${id}-ws`}
          className="select"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={`${id}-path`}
        >
          {workspaces.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="icon-btn icon-btn--bordered"
          onClick={() => setBrowsing(true)}
          aria-label="Add a workspace folder"
          title="Add a workspace folder"
        >
          <FolderOpen size={16} aria-hidden />
        </button>
      </div>
      <span className="field__hint mono picker__path" id={`${id}-path`} title={selected?.path}>
        {selected?.path ?? "Choose where the agent may work."}
      </span>
      <FolderBrowser isOpen={isBrowsing} onClose={() => setBrowsing(false)} onPick={add} />
    </div>
  );
}
