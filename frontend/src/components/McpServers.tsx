import { useId, useState } from "react";
import { AlertTriangle, Pencil, Plug, Plus, RefreshCw, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { McpServer, McpServerInput, McpToolMode } from "../api/types";
import { useResource } from "../hooks/useResource";
import { McpServerForm } from "./McpServerForm";
import { Switch } from "./Switch";

const MODES: { mode: McpToolMode; label: string; hint: string }[] = [
  { mode: "off", label: "Off", hint: "Agents never see this tool" },
  { mode: "ask", label: "Ask", hint: "Wait for my approval each time" },
  { mode: "auto", label: "Auto", hint: "Run without asking" },
];

/** MCP servers: add, discover tools, and choose Off / Ask / Auto per tool. */
export function McpServers() {
  const id = useId();
  const servers = useResource(api.listMcpServers);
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

  const remove = (server: McpServer) => {
    if (!window.confirm(`Remove the MCP server "${server.name}" and its saved settings?`)) return;
    void act(server.id, () => api.deleteMcpServer(server.id));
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

  const list = servers.data ?? [];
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
        what you trust. Only executors get these tools — planners and reviewers stay read-only.
      </p>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      {servers.loading && !servers.data && <p className="working">Loading servers…</p>}
      {servers.error && !servers.data && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {servers.error}
        </div>
      )}
      {servers.data && list.length === 0 && (
        <p className="field__hint">No MCP servers yet. Add one to see the tools it offers.</p>
      )}

      {list.map((server) => (
        <article key={server.id} className="mcp" aria-busy={busy === server.id}>
          <header className="mcp__head">
            <div className="mcp__titles">
              <h3 className="mcp__name">{server.name}</h3>
              <code className="mcp__command">
                {[server.command, ...server.args].join(" ")}
              </code>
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
                  </div>
                </fieldset>
              ))}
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
