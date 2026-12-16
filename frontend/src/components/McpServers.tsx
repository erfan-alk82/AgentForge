import { useId, useState } from "react";
import {
  AlertTriangle,
  BookMarked,
  Pencil,
  Plug,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "./States";
import { CopyButton } from "./ui/CopyButton";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { McpServer, McpServerInput, McpToolMode } from "../api/types";
import { useResource } from "../hooks/useResource";
import { McpServerForm } from "./McpServerForm";
import { Switch } from "./Switch";

const PRESET = "projectmem";
const CMD = "uv sync";

const MODES: { mode: McpToolMode; label: string; hint: string }[] = [
  { mode: "off", label: "Off", hint: "Agents never see this tool" },
  { mode: "ask", label: "Ask", hint: "Wait for my approval each time" },
  { mode: "auto", label: "Auto", hint: "Run without asking" },
];

/** MCP servers: add, discover tools, and choose Off / Ask / Auto per tool. */
export function McpServers() {
  const id = useId();
  const servers = useResource(api.listMcpServers);
  const preset = useResource(api.projectmemPreset);
  const [editing, setEditing] = useState<McpServer | null>(null);
  const [isFormOpen, setFormOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const act = async (serverId: string, action: () => Promise<unknown>) => {
    setBusy(serverId);
    setError(null);
    try {
      await action();
      await servers.reload();
    } catch (err) {
      setError(errorMessage(err));
      await servers.reload();
    } finally {
      setBusy(null);
    }
  };

  const save = async (input: McpServerInput) => {
    if (editing) await api.updateMcpServer(editing.id, input);
    else await api.createMcpServer(input);
    setFormOpen(false);
    await servers.reload();
  };

  const open = (server: McpServer | null) => {
    setEditing(server);
    setFormOpen(true);
  };

  const remove = async (server: McpServer) => {
    const confirmed = await confirmAction({
      message: `Remove the MCP server "${server.name}" and its saved settings?`,
      confirmLabel: "Remove server",
      tone: "danger",
    });
    if (!confirmed) return;
    void act(server.id, async () => {
      await api.deleteMcpServer(server.id);
      toast("MCP server removed");
    });
  };

  const toggle = (server: McpServer, enabled: boolean) =>
    void act(server.id, () =>
      api.updateMcpServer(server.id, {
        name: server.name,
        command: server.command,
        args: server.args,
        env: Object.fromEntries(server.env_names.map((n) => [n, null])),
        enabled,
      }),
    );

  const recordOutcomes = (server: McpServer, record: boolean) =>
    void act(server.id, () =>
      api.updateMcpServer(server.id, {
        name: server.name,
        command: server.command,
        args: server.args,
        env: Object.fromEntries(server.env_names.map((n) => [n, null])),
        enabled: server.enabled,
        record_outcomes: record,
      }),
    );

  const list = servers.data ?? [];
  const hasPreset = list.some((s) => s.name.toLowerCase() === PRESET);
  return (
    <section className="panel stack" aria-labelledby={`${id}-mcp`}>
      <div className="integration__head">
        <Plug size={22} aria-hidden />
        <h2 className="panel__title integration__title" id={`${id}-mcp`}>
          MCP servers
        </h2>
        <button type="button" className="btn mcp__add" onClick={() => open(null)}>
          <Plus size={14} aria-hidden /> Add server
        </button>
      </div>
      <p className="page__lede">
        Give agents tools from Model Context Protocol servers. Every tool starts off; turn on only
        what you trust. Executors get every tool you turn on; planners and reviewers get only the
        ones you also mark read-only.
      </p>

      {servers.data && !hasPreset && preset.data && (
        <div className="mcp-preset">
          <BookMarked size={18} aria-hidden />
          <div className="mcp-preset__text">
            <strong>Project memory with projectmem</strong>
            <span className="field__hint" id={`${id}-preset-hint`}>
              {preset.data.available ? (
                "Agents learn what already failed in a folder. Read tools run on Auto, write tools on Ask."
              ) : (
                <>
                  Missing from this installation. Run <code>{CMD}</code> in{" "}
                  <code>backend/</code> or rebuild the Docker image, then restart AgentForge.
                </>
              )}
            </span>
          </div>
          <button
            type="button"
            className="btn"
            disabled={!preset.data.available || busy === PRESET}
            aria-describedby={`${id}-preset-hint`}
            onClick={() => void act(PRESET, api.addProjectmemPreset)}
          >
            {busy === PRESET ? "Adding…" : "Add projectmem"}
          </button>
        </div>
      )}

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      {servers.loading && !servers.data && <LoadingState label="Loading servers…" rows={2} />}
      {servers.error && !servers.data && (
        <LoadError message={servers.error} onRetry={servers.reload} />
      )}
      {servers.data && list.length === 0 && (
        <p className="field__hint">No MCP servers yet. Add one to see the tools it offers.</p>
      )}

      {list.map((server) => (
        <article key={server.id} className="mcp" aria-busy={busy === server.id}>
          <header className="mcp__head">
            <div className="mcp__titles">
              <h3 className="mcp__name">{server.name}</h3>
              <span className="copy-row">
                <code className="mcp__command">{[server.command, ...server.args].join(" ")}</code>
                <CopyButton text={[server.command, ...server.args].join(" ")} what="command" />
              </span>
              {server.env_names.length > 0 && (
                <span className="field__hint">Environment: {server.env_names.join(", ")}</span>
              )}
            </div>
            <div className="mcp__actions">
              <Switch
                label="Enabled"
                isChecked={server.enabled}
                isDisabled={busy === server.id}
                onChange={(enabled) => toggle(server, enabled)}
              />
              <button
                type="button"
                className="btn"
                disabled={busy === server.id}
                onClick={() => void act(server.id, () => api.discoverMcpTools(server.id))}
              >
                <RefreshCw size={14} aria-hidden />
                {busy === server.id ? "Working…" : "Discover tools"}
              </button>
              <button
                type="button"
                className="icon-btn icon-btn--bordered"
                aria-label={`Edit ${server.name}`}
                onClick={() => open(server)}
              >
                <Pencil size={14} aria-hidden />
              </button>
              <button
                type="button"
                className="icon-btn icon-btn--bordered mcp__remove"
                aria-label={`Remove ${server.name}`}
                onClick={() => remove(server)}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </div>
          </header>

          {server.last_error && (
            <p className="perm__warning" role="note">
              <AlertTriangle size={14} aria-hidden /> {server.last_error}
            </p>
          )}
          {server.tools.length === 0 ? (
            <p className="field__hint">No tools discovered yet. Press “Discover tools”.</p>
          ) : (
            <div className="perm">
              {server.tools.map((tool) => (
                <fieldset key={tool.name} className="perm__row">
                  <legend className="perm__label">
                    <span className="mono">{tool.name}</span>
                    {tool.description && <span className="perm__tools">{tool.description}</span>}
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
                          name={`${id}-${server.id}-${tool.name}`}
                          value={mode}
                          checked={tool.mode === mode}
                          disabled={busy === server.id}
                          onChange={() =>
                            void act(server.id, () =>
                              api.setMcpToolModes(server.id, { [tool.name]: mode }),
                            )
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
                        disabled={busy === server.id}
                        onChange={(e) =>
                          void act(server.id, () =>
                            api.setMcpToolReadOnly(server.id, { [tool.name]: e.target.checked }),
                          )
                        }
                      />
                      Read-only
                    </label>
                  </div>
                </fieldset>
              ))}
            </div>
          )}
          {(server.record_outcomes || server.tools.some((t) => t.name === "record_fix")) && (
            <div className="mcp__record">
              <Switch
                label="Record task outcomes"
                isChecked={server.record_outcomes}
                isDisabled={busy === server.id}
                onChange={(record) => recordOutcomes(server, record)}
              />
              <span className="field__hint">
                Saves reviewer send-backs, approved results and your rejection notes to this
                server. Each write follows its tool’s setting above, so Ask still asks.
              </span>
            </div>
          )}
        </article>
      ))}

      <McpServerForm
        isOpen={isFormOpen}
        server={editing}
        onClose={() => setFormOpen(false)}
        onSave={save}
      />
    </section>
  );
}
