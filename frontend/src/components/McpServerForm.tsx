import { useEffect, useId, useState } from "react";
import { XCircle } from "lucide-react";
import { errorMessage } from "../api/client";
import type { McpServer, McpServerInput } from "../api/types";
import { Drawer } from "./Drawer";

const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$/;
const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;

/** One argument per line; blank lines are ignored. */
export function parseArgs(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/**
 * `NAME=value` sets a variable; a bare `NAME` keeps the value saved before
 * (values are never sent back to the browser); a name left out is removed.
 */
export function parseEnv(text: string): { env: Record<string, string | null>; error?: string } {
  const env: Record<string, string | null> = {};
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const eq = line.indexOf("=");
    const name = (eq === -1 ? line : line.slice(0, eq)).trim();
    if (!ENV_NAME.test(name)) return { env, error: `"${name}" is not a valid variable name.` };
    env[name] = eq === -1 ? null : line.slice(eq + 1);
  }
  return { env };
}

export function validateServer(name: string, command: string): string | null {
  if (!NAME_PATTERN.test(name.trim())) {
    return "Name: letters, digits, - and _ only (up to 40), starting with a letter or digit.";
  }
  if (!command.trim()) return "Enter the command that starts the server.";
  return null;
}

type Props = {
  isOpen: boolean;
  server: McpServer | null;
  onClose: () => void;
  onSave: (input: McpServerInput) => Promise<void>;
};

export function McpServerForm({ isOpen, server, onClose, onSave }: Props) {
  const id = useId();
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");
  const [args, setArgs] = useState("");
  const [env, setEnv] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setName(server?.name ?? "");
    setCommand(server?.command ?? "");
    setArgs(server?.args.join("\n") ?? "");
    setEnv(server?.env_names.join("\n") ?? "");
    setError(null);
  }, [isOpen, server]);

  const submit = async () => {
    const invalid = validateServer(name, command);
    const parsed = parseEnv(env);
    if (invalid || parsed.error) {
      setError(invalid ?? parsed.error ?? null);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        name: name.trim(),
        command: command.trim(),
        args: parseArgs(args),
        env: parsed.env,
        enabled: server?.enabled ?? true,
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      title={server ? `Edit ${server.name}` : "Add MCP server"}
      description="A local program that speaks MCP over stdin/stdout. It runs with your rights."
      onSubmit={() => void submit()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving} aria-busy={isSaving}>
            {isSaving ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-name`}>
          Name
        </label>
        <input dir="auto"
          id={`${id}-name`}
          className="input"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="filesystem"
          autoComplete="off"
        />
        <span className="field__hint">Agents see its tools as mcp_&lt;name&gt;_&lt;tool&gt;.</span>
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-command`}>
          Command
        </label>
        <input dir="auto"
          id={`${id}-command`}
          className="input mono"
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          placeholder="npx"
          spellCheck={false}
          autoComplete="off"
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-args`}>
          Arguments
        </label>
        <textarea dir="ltr"
          id={`${id}-args`}
          className="input mono"
          rows={3}
          value={args}
          onChange={(e) => setArgs(e.target.value)}
          placeholder={"-y\n@modelcontextprotocol/server-filesystem\nD:\\projects"}
          spellCheck={false}
          aria-describedby={`${id}-args-hint`}
        />
        <span className="field__hint" id={`${id}-args-hint`}>
          One per line. Changing the command or arguments clears the discovered tools. Write{" "}
          <code>{"{workspace}"}</code> where the server needs the task’s folder.
        </span>
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-env`}>
          Environment variables
        </label>
        <textarea dir="ltr"
          id={`${id}-env`}
          className="input mono"
          rows={3}
          value={env}
          onChange={(e) => setEnv(e.target.value)}
          placeholder="API_TOKEN=…"
          spellCheck={false}
          autoComplete="off"
          aria-describedby={`${id}-env-hint`}
        />
        <span className="field__hint" id={`${id}-env-hint`}>
          NAME=value, one per line. Values stay on this machine, are never shown again and never
          reach models. A name without “=” keeps its saved value; delete a line to remove it.
        </span>
      </div>
    </Drawer>
  );
}
