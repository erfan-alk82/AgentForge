import { useEffect, useId, useState } from "react";
import { Copy, Download } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { PackageExport, PackageExportInput } from "../api/types";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadError, LoadingState } from "./States";

export type ExportChoice = {
  /** Shown in the title and used for the suggested package name. */
  title: string;
  agentIds?: string[];
  workflowIds?: string[];
};

const PACKAGE_NAME = /^[a-z0-9][a-z0-9_-]{0,59}$/;
const VERSION = /^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$/;

function slug(text: string): string {
  const cleaned = text.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return cleaned.replace(/^-+|-+$/g, "").slice(0, 60) || "package";
}

/** What a package will hold, and its details, before it is downloaded or copied. */
export function ExportDialog({
  choice,
  onClose,
}: {
  choice: ExportChoice | null;
  onClose: () => void;
}) {
  if (!choice) return null;
  return <ExportForm key={JSON.stringify(choice)} choice={choice} onClose={onClose} />;
}

function ExportForm({ choice, onClose }: { choice: ExportChoice; onClose: () => void }) {
  const id = useId();
  const [form, setForm] = useState({
    name: slug(choice.title),
    version: "1.0.0",
    description: "",
    author: "",
    license: "",
    changelog: "",
  });
  const [contents, setContents] = useState<PackageExport | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [wasTried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setBusy] = useState(false);
  const servers = useResource(api.listMcpServers);
  const [needed, setNeeded] = useState<string[]>([]);
  const ids = { agent_ids: choice.agentIds ?? [], workflow_ids: choice.workflowIds ?? [] };

  const read = async () => {
    setLoadError(null);
    try {
      setContents(await api.exportPackage({ name: slug(choice.title), ...ids }));
    } catch (err) {
      setLoadError(errorMessage(err));
    }
  };
  useEffect(() => {
    void read();
    // The choice is fixed for the life of this form (see its key).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const problems: Partial<Record<keyof typeof form, string>> = {
    ...(PACKAGE_NAME.test(form.name)
      ? {}
      : { name: "Use lowercase letters, digits, - and _, for example code-review." }),
    ...(VERSION.test(form.version) ? {} : { version: "Write the version like 1.0.0." }),
  };

  const build = async (deliver: (input: PackageExport) => Promise<void> | void) => {
    setTried(true);
    const [first] = Object.keys(problems);
    if (first) {
      document.getElementById(`${id}-${first}`)?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const input: PackageExportInput = { ...form, ...ids, mcp_server_ids: needed };
      const result = await api.exportPackage(input);
      setContents(result);
      await deliver(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const download = () =>
    build(({ document: text }) => {
      const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
      const link = window.document.createElement("a");
      link.href = url;
      link.download = `${form.name}.agentpkg.json`;
      link.click();
      URL.revokeObjectURL(url);
      toast("Package downloaded");
      onClose();
    });

  const copy = () =>
    build(async ({ document: text }) => {
      await navigator.clipboard.writeText(text);
      toast("Package copied");
    });

  const field = (key: keyof typeof form, label: string, multiline = false) => {
    const problem = wasTried ? problems[key] : undefined;
    const shared = {
      "aria-invalid": Boolean(problem),
      "aria-describedby": problem ? `${id}-${key}-error` : undefined,
      id: `${id}-${key}`,
      value: form[key],
      onChange: (event: { target: { value: string } }) =>
        setForm((current) => ({ ...current, [key]: event.target.value })),
    };
    return (
      <div className="field">
        <label dir="auto" className="field__label" htmlFor={`${id}-${key}`}>
          {label}
        </label>
        {multiline ? (
          <textarea className="textarea textarea--short" rows={3} {...shared} />
        ) : (
          <input className="input" {...shared} />
        )}
        {problem && (
          <span className="field__error" id={`${id}-${key}-error`} role="alert">
            {problem}
          </span>
        )}
      </div>
    );
  };

  const lists = contents
    ? ([
        ["Workflows", contents.workflows],
        ["Agents", contents.agents],
        ["Skills", contents.skills],
      ] as const)
    : [];

  return (
    <Drawer
      isOpen
      title={`Export ${choice.title}`}
      description="A file others can review and install."
      onClose={onClose}
      onSubmit={() => void download()}
      footer={
        <>
          <button type="button" className="btn" disabled={isBusy || !contents} onClick={() => void copy()}>
            <Copy size={15} aria-hidden /> Copy JSON
          </button>
          <button type="submit" className="btn btn--primary" disabled={isBusy || !contents}>
            <Download size={15} aria-hidden /> Download
          </button>
        </>
      }
    >
      <div className="stack">
        {loadError && <LoadError message={loadError} onRetry={read} />}
        {!contents && !loadError && <LoadingState label="Reading what is inside…" rows={2} />}
        {contents && (
          <section aria-label="Inside the package">
            {lists.map(
              ([label, names]) =>
                names.length > 0 && (
                  <p key={label}>
                    <strong>{label}:</strong> {names.join(", ")}
                  </p>
                ),
            )}
            <p className="field__hint">
              Not included: models and keys, approval settings, MCP server setup and memory.
              Whoever installs it sets those up.
            </p>
          </section>
        )}
        {contents && contents.warnings.length > 0 && (
          <div className="notice notice--info" role="status">
            <p>Check before you share:</p>
            <ul>
              {contents.warnings.map((warning) => (
                <li key={`${warning.where}-${warning.what}`}>
                  {warning.where} holds {warning.what}.
                </li>
              ))}
            </ul>
          </div>
        )}
        {servers.data && servers.data.length > 0 && (
          <fieldset className="form-section">
            <legend className="field__label">MCP servers it needs</legend>
            {servers.data.map((server) => (
              <label className="check" key={server.id}>
                <input
                  type="checkbox"
                  checked={needed.includes(server.id)}
                  onChange={(event) =>
                    setNeeded((list) =>
                      event.target.checked
                        ? [...list, server.id]
                        : list.filter((x) => x !== server.id),
                    )
                  }
                />
                <span dir="auto" className="check__label">{server.name}</span>
              </label>
            ))}
            <span className="field__hint">
              Only the name and the names of switched-on tools travel.
            </span>
          </fieldset>
        )}
        {field("name", "Package name")}
        {field("version", "Version")}
        {field("description", "Description (optional)", true)}
        {field("author", "Author (optional)")}
        {field("license", "License (optional)")}
        {field("changelog", "What changed in this version (optional)", true)}
        {error && (
          <div dir="auto" className="notice notice--error" role="alert">
            {error}
          </div>
        )}
      </div>
    </Drawer>
  );
}
