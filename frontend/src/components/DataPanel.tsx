import { useState } from "react";
import { Download, Upload } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ImportResult, PruneCounts, RetentionRules } from "../api/types";
import { useResource } from "../hooks/useResource";
import { withAcknowledgement } from "../lib/acknowledge";
import { confirmAction } from "../lib/confirm";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

/** Export, import and retention for the current project. Shown to its owner. */
export function DataPanel() {
  const projects = useResource(api.projects);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;
  return (
    <>
      <TransferSection key={`transfer-${current.id}`} />
      <RetentionSection key={`retention-${current.id}`} />
    </>
  );
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

function summary(result: ImportResult): string {
  const added = [
    `${result.agents} agents`,
    `${result.workflows} workflows`,
    `${result.skills} skills`,
    `${result.chats} chats`,
    `${result.runs} tasks`,
  ].join(", ");
  const skipped = result.skills_already_there
    ? ` ${result.skills_already_there} skills were already here.`
    : "";
  return `Added ${added}.${skipped}`;
}

function TransferSection() {
  const [history, setHistory] = useState(true);
  const [applySettings, setApplySettings] = useState(false);
  const [busy, setBusy] = useState<"export" | "import" | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);

  const run = async (kind: "export" | "import", work: () => Promise<string>) => {
    setBusy(kind);
    setError(null);
    setMessage("");
    try {
      setMessage(await work());
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const exportData = () =>
    run("export", async () => {
      const data = await api.exportData(history);
      download("agentforge-export.json", JSON.stringify(data, null, 1));
      return data.truncated ? "Exported. Only the newest history fitted in the file." : "Exported.";
    });

  const importData = (file: File) =>
    run("import", async () => {
      const text = await file.text();
      const result = await withAcknowledgement("Import anyway", (acknowledged) =>
        api.importData(text, { applySettings, acknowledged }),
      );
      return result ? summary(result) : "Nothing was imported.";
    });

  return (
    <section className="split" aria-labelledby="transfer-title">
      <div className="split__intro">
        <h3 className="panel__title" id="transfer-title">
          Export and import
        </h3>
        <p className="field__hint">
          One JSON file with this project’s workflows, chats and task history, and the agents and
          skills. It can contain anything you or an agent wrote, so keep it private.
        </p>
        <p className="field__hint">
          Not in the file, so set these up again: model providers and API keys, GitHub tokens, MCP
          servers, users and passwords, approval defaults, workspaces, memory, specifications, the
          tracker and unfinished tasks.
        </p>
      </div>
      <div className="split__body panel stack">
        <label className="check">
          <input type="checkbox" checked={history} onChange={() => setHistory(!history)} />
          <span className="check__label">
            Include chats and task history
            <span className="check__hint">Only what you can read yourself.</span>
          </span>
        </label>
        <div className="form-actions">
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy !== null}
            onClick={() => void exportData()}
          >
            <Download size={14} aria-hidden /> {busy === "export" ? "Exporting…" : "Export"}
          </button>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={applySettings}
            onChange={() => setApplySettings(!applySettings)}
          />
          <span className="check__label">
            Also replace the team roles and default workflow
            <span className="check__hint">
              Everything else is added next to what you have. Nothing is overwritten.
            </span>
          </span>
        </label>
        <label className="field">
          <span className="field__label">
            <Upload size={14} aria-hidden /> Import a file
          </span>
          <input
            className="input"
            type="file"
            accept="application/json,.json"
            disabled={busy !== null}
            onChange={(event) => {
              const file = event.target.files?.[0];
              // Cleared so choosing the same file again imports it again.
              event.target.value = "";
              if (file) void importData(file);
            }}
          />
        </label>
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <p className="field__hint" role="status">
          {busy === "import" ? "Importing…" : message}
        </p>
      </div>
    </section>
  );
}

const RULES: { key: keyof RetentionRules; label: string; hint: string }[] = [
  {
    key: "run_events_days",
    label: "Delete task timelines after (days)",
    hint: "The task and its result stay.",
  },
  {
    key: "runs_days",
    label: "Delete finished tasks after (days)",
    hint: "With their timelines and approvals.",
  },
  {
    key: "chats_days",
    label: "Delete chats after (days)",
    hint: "Counted from the last message. Includes everyone’s chats in this project.",
  },
];

function deletion(counts: PruneCounts): string {
  return (
    `${counts.runs} tasks, ${counts.events} timeline entries, ${counts.chats} chats ` +
    `and ${counts.chat_messages} chat messages`
  );
}

function RetentionSection() {
  const stored = useResource(api.getRetention);
  const [draft, setDraft] = useState<Partial<Record<keyof RetentionRules, string>>>({});
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const saved = (key: keyof RetentionRules) => String(stored.data?.[key] ?? "");
  const value = (key: keyof RetentionRules) => draft[key] ?? saved(key);
  const isDirty = Boolean(stored.data) && RULES.some(({ key }) => value(key) !== saved(key));

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    const days = (key: keyof RetentionRules) => (value(key) ? Number(value(key)) : null);
    const rules: RetentionRules = {
      run_events_days: days("run_events_days"),
      runs_days: days("runs_days"),
      chats_days: days("chats_days"),
    };
    try {
      if (Object.values(rules).some((entry) => entry !== null)) {
        const counts = await api.previewRetention(rules);
        const confirmed = await confirmAction({
          message:
            `This deletes ${deletion(counts)} now, and keeps deleting as history gets older. ` +
            "It can’t be undone.",
          confirmLabel: "Delete and turn on",
          tone: "danger",
        });
        if (!confirmed) {
          setStatus("idle");
          return;
        }
      }
      await api.setRetention(rules);
      await stored.reload();
      setDraft({});
      setStatus("saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("idle");
    }
  };

  return (
    <section className="split" aria-labelledby="retention-title">
      <div className="split__intro">
        <h3 className="panel__title" id="retention-title">
          Retention
        </h3>
        <p className="field__hint">
          Leave a field empty to keep that history forever. Running tasks, tasks that can resume and
          tasks the tracker points at are never deleted, and neither is the audit log. Backups made
          earlier still hold what was deleted.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        {RULES.map((rule) => (
          <label className="field" key={rule.key}>
            <span className="field__label">{rule.label}</span>
            <input
              className="input"
              type="number"
              min={1}
              max={3650}
              step={1}
              placeholder="Forever"
              value={value(rule.key)}
              onChange={(event) => {
                setDraft({ ...draft, [rule.key]: event.target.value });
                setStatus("idle");
              }}
            />
            <span className="field__hint">{rule.hint}</span>
          </label>
        ))}
        {(error ?? stored.error) && (
          <p className="field__error" role="alert">
            {error ?? stored.error}
          </p>
        )}
        <SaveRow status={status} isDirty={isDirty} label="Save retention" />
      </form>
    </section>
  );
}
