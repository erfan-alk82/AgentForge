import { useId, useState } from "react";
import { AlertTriangle, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { McpServer, McpServerInput, McpToolMode } from "../../api/types";
import { confirmAction } from "../../lib/confirm";
import { toast } from "../../lib/toast";
import { Switch } from "../Switch";
import { CopyButton } from "../ui/CopyButton";

const MODES: { mode: McpToolMode; label: string; hint: string }[] = [
  { mode: "off", label: "Off", hint: "Agents never see this tool" },
  { mode: "ask", label: "Ask", hint: "Wait for my approval each time" },
  { mode: "auto", label: "Auto", hint: "Run without asking" },
];

type Props = {
  server: McpServer;
  onEdit: () => void;
  onChanged: () => Promise<unknown>;
};

/** "12 tools: 3 on Auto, 2 on Ask, 7 off" */
function toolSummary({ tools }: McpServer): string {
  const count = (mode: McpToolMode) => tools.filter((tool) => tool.mode === mode).length;
  const parts = [
    count("auto") && `${count("auto")} on Auto`,
    count("ask") && `${count("ask")} on Ask`,
    count("off") && `${count("off")} off`,
  ].filter(Boolean);
  return `${tools.length} ${tools.length === 1 ? "tool" : "tools"}: ${parts.join(", ")}`;
}

/** One MCP server: its command, whether it is on, and what agents may use of it. */
export function McpServerCard({ server, onEdit, onChanged }: Props) {
  const id = useId();
  const [busy, setBusy] = useState<"tools" | "change" | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Nothing turned on yet: choosing tools is the next step, so they are in view.
  const [isOpen, setOpen] = useState(() => server.tools.every((tool) => tool.mode === "off"));
  const command = [server.command, ...server.args].join(" ");
  const isBusy = busy !== null;

  const act = async (action: () => Promise<unknown>, kind: "tools" | "change" = "change") => {
    setBusy(kind);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    }
    await onChanged();
    setBusy(null);
  };
  const update = (change: Partial<McpServerInput>) =>
    void act(() =>
      api.updateMcpServer(server.id, {
        name: server.name,
        command: server.command,
        args: server.args,
        env: Object.fromEntries(server.env_names.map((name) => [name, null])),
        enabled: server.enabled,
        ...change,
      }),
    );
  const discover = () => {
    setOpen(true);
    void act(() => api.discoverMcpTools(server.id), "tools");
  };
  const remove = async () => {
    const confirmed = await confirmAction({
      message: `Remove the MCP server "${server.name}" and its saved settings?`,
      confirmLabel: "Remove server",
      tone: "danger",
    });
    if (!confirmed) return;
    void act(async () => {
      await api.deleteMcpServer(server.id);
      toast("MCP server removed");
    });
  };

  return (
    <article className="mcp" aria-labelledby={`${id}-name`} aria-busy={isBusy}>
      <header className="mcp__head">
        <div className="mcp__titles">
          <h3 dir="auto" className="mcp__name" id={`${id}-name`}>
            {server.name}
          </h3>
          <span className="copy-row">
            <code className="mcp__command">{command}</code>
            <CopyButton text={command} what="command" />
          </span>
          {server.env_names.length > 0 && (
            <span className="field__hint">Environment: {server.env_names.join(", ")}</span>
          )}
        </div>
        <div className="mcp__actions">
          <Switch
            label="Enabled"
            isChecked={server.enabled}
            isDisabled={isBusy}
            onChange={(enabled) => update({ enabled })}
          />
          <button type="button" className="btn" disabled={isBusy} onClick={discover}>
            <RefreshCw size={14} aria-hidden />
            {busy === "tools" ? "Looking…" : "Discover tools"}
          </button>
          <button
            type="button"
            className="icon-btn icon-btn--bordered"
            aria-label={`Edit ${server.name}`}
            onClick={onEdit}
          >
            <Pencil size={14} aria-hidden />
          </button>
          <button
            type="button"
            className="icon-btn icon-btn--bordered mcp__remove"
            aria-label={`Remove ${server.name}`}
            onClick={() => void remove()}
          >
            <Trash2 size={14} aria-hidden />
          </button>
        </div>
      </header>

      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      {server.last_error && server.last_error !== error && (
        <p className="perm__warning" role="note">
          <AlertTriangle size={14} aria-hidden /> {server.last_error}
        </p>
      )}
      {server.tools.length === 0 ? (
        <p className="field__hint">No tools discovered yet. Press “Discover tools”.</p>
      ) : (
        <details
          className="disclosure"
          open={isOpen}
          onToggle={(event) => setOpen(event.currentTarget.open)}
        >
          <summary>{toolSummary(server)}</summary>
          <div className="perm">
            {server.tools.map((tool) => (
              <fieldset key={tool.name} className="perm__row">
                <legend className="perm__label">
                  <span className="mono">{tool.name}</span>
                  {tool.description && <span dir="auto" className="perm__tools">{tool.description}</span>}
                </legend>
                <div className="perm__modes">
                  {MODES.map(({ mode, label, hint }) => (
                    <label
                      key={mode}
                      className="perm__mode"
                      data-mode={mode}
                      data-checked={tool.mode === mode}
                      title={hint}
                    >
                      <input
                        type="radio"
                        name={`${id}-${tool.name}`}
                        value={mode}
                        checked={tool.mode === mode}
                        disabled={isBusy}
                        onChange={() =>
                          void act(() => api.setMcpToolModes(server.id, { [tool.name]: mode }))
                        }
                      />
                      {label}
                    </label>
                  ))}
                  <label
                    className="mcp__read-only"
                    title="Also give this tool to planners and reviewers. Mark only tools that change nothing."
                  >
                    <input
                      type="checkbox"
                      checked={tool.read_only}
                      disabled={isBusy}
                      onChange={(event) =>
                        void act(() =>
                          api.setMcpToolReadOnly(server.id, {
                            [tool.name]: event.target.checked,
                          }),
                        )
                      }
                    />
                    Read-only
                  </label>
                </div>
              </fieldset>
            ))}
          </div>
        </details>
      )}
      {(server.record_outcomes || server.tools.some((tool) => tool.name === "record_fix")) && (
        <div className="mcp__record">
          <Switch
            label="Record task outcomes"
            isChecked={server.record_outcomes}
            isDisabled={isBusy}
            onChange={(record_outcomes) => update({ record_outcomes })}
          />
          <span className="field__hint">
            Saves reviewer send-backs, approved results and your rejection notes to this server.
            Each write follows its tool’s setting above, so Ask still asks.
          </span>
        </div>
      )}
    </article>
  );
}
