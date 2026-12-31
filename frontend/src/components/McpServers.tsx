import { useId, useState } from "react";
import { BookMarked, Plug, Plus } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { McpServer, McpServerInput } from "../api/types";
import { useResource } from "../hooks/useResource";
import { McpServerCard } from "./integrations/McpServerCard";
import { McpServerForm } from "./McpServerForm";
import { LoadError, LoadingState, StaleNotice } from "./States";

const PRESET = "projectmem";
const CMD = "uv sync";

/** MCP servers: add, discover tools, and choose Off / Ask / Auto per tool. */
export function McpServers() {
  const id = useId();
  const servers = useResource(api.listMcpServers);
  const preset = useResource(api.projectmemPreset);
  const [editing, setEditing] = useState<McpServer | null>(null);
  const [isFormOpen, setFormOpen] = useState(false);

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

  const list = servers.data ?? [];
  const hasPreset = list.some((server) => server.name.toLowerCase() === PRESET);
  return (
    <section className="panel stack" aria-labelledby={`${id}-mcp`}>
      <div className="integration__head">
        <Plug size={22} aria-hidden />
        <h2 className="panel__title integration__title" id={`${id}-mcp`}>
          MCP servers
        </h2>
        <div className="integration__actions">
          <button type="button" className="btn" onClick={() => open(null)}>
            <Plus size={14} aria-hidden /> Add server
          </button>
        </div>
      </div>
      <p className="page__lede">
        Give agents tools from Model Context Protocol servers. Every tool starts off; turn on only
        what you trust. Executors get every tool you turn on; planners and reviewers get only the
        ones you also mark read-only.
      </p>

      {servers.loading && !servers.data && <LoadingState label="Loading servers…" rows={2} />}
      {servers.error &&
        (servers.data ? (
          <StaleNotice onRetry={servers.reload} />
        ) : (
          <LoadError message={servers.error} onRetry={servers.reload} />
        ))}
      {servers.data && list.length === 0 && (
        <p className="field__hint">No MCP servers yet. Add one to see the tools it offers.</p>
      )}
      {list.map((server) => (
        <McpServerCard
          key={server.id}
          server={server}
          onEdit={() => open(server)}
          onChanged={servers.reload}
        />
      ))}
      {servers.data && !hasPreset && preset.data && (
        <ProjectmemPreset isAvailable={preset.data.available} onAdded={servers.reload} />
      )}

      <McpServerForm
        isOpen={isFormOpen}
        server={editing}
        onClose={() => setFormOpen(false)}
        onSave={save}
      />
    </section>
  );
}

function ProjectmemPreset({
  isAvailable,
  onAdded,
}: {
  isAvailable: boolean;
  onAdded: () => Promise<unknown>;
}) {
  const id = useId();
  const [isAdding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const add = async () => {
    setAdding(true);
    setError(null);
    try {
      await api.addProjectmemPreset();
      await onAdded();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="mcp-preset">
      <BookMarked size={18} aria-hidden />
      <div className="mcp-preset__text">
        <strong>Project memory with projectmem</strong>
        <span className="field__hint" id={`${id}-hint`}>
          {isAvailable ? (
            "Agents learn what already failed in a folder. Read tools run on Auto, write tools on Ask."
          ) : (
            <>
              Missing from this installation. Run <code>{CMD}</code> in <code>backend/</code> or
              rebuild the Docker image, then restart AgentForge.
            </>
          )}
        </span>
        {error && (
          <span dir="auto" className="field__error" role="alert">
            {error}
          </span>
        )}
      </div>
      <button
        type="button"
        className="btn"
        disabled={!isAvailable || isAdding}
        aria-describedby={`${id}-hint`}
        onClick={() => void add()}
      >
        {isAdding ? "Adding…" : "Add projectmem"}
      </button>
    </div>
  );
}
