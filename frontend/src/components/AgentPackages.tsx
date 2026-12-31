import { useId, useState, type ReactNode } from "react";
import {
  CheckCircle2,
  Download,
  FlaskConical,
  Lock,
  PackagePlus,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { ExportDialog, type ExportChoice } from "./ExportDialog";
import { PackageChoices, usePackageChoices } from "./PackageChoices";
import { PackageNeeds } from "./PackageNeeds";
import { SkillFindings } from "./SkillFindings";
import { LoadError, LoadingState } from "./States";
import { CopyButton } from "./ui/CopyButton";
import { Select } from "./ui/Select";
import { withAcknowledgement } from "../lib/acknowledge";
import { confirmAction } from "../lib/confirm";
import { modelLabel } from "../lib/format";
import { toast } from "../lib/toast";
import type {
  Agent,
  PackageEvalResult,
  PackageInfo,
  PackagePreview,
  Provider,
  Workflow,
} from "../api/types";
import { useResource } from "../hooks/useResource";
import { FileButton } from "./ui/FileButton";

type Props = {
  agents: readonly Agent[];
  workflows?: readonly Workflow[];
  providers: readonly Provider[];
  /** Called after agents or workflows were added or removed. */
  onChanged: () => void;
};

const SIGNATURE_LABEL: Record<PackageInfo["signature"], string> = {
  valid: "Signed",
  unsigned: "Not signed",
  invalid: "Invalid signature",
  unverifiable: "Signed, but this computer can’t verify it",
};

/** Install, try, remove and export shareable agent packages. */
export function AgentPackages({ agents, workflows = [], providers, onChanged }: Props) {
  const id = useId();
  const installed = useResource(api.listPackages);
  const hub = useResource(api.packageHub);
  const [source, setSource] = useState("");
  const [preview, setPreview] = useState<PackagePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const choices = usePackageChoices();
  // Where the document under review was downloaded from, kept to look for updates later.
  const [from, setFrom] = useState("");

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const review = (input: { source: string } | { document: string }) =>
    void run(async () => {
      setPreview(null);
      choices.reset();
      setFrom("source" in input ? input.source : "");
      setPreview(await api.previewPackage(input));
    });

  const reviewFile = (file: File) =>
    void run(async () => {
      setPreview(null);
      choices.reset();
      setFrom("");
      setPreview(await api.previewPackage({ document: await file.text() }));
    });

  const install = () =>
    void run(async () => {
      if (!preview) return;
      const saved = await withAcknowledgement("Install anyway", (acknowledged) =>
        api.installPackage(preview.document, preview.package.digest, acknowledged, {
          ...choices.options(preview),
          ...(from ? { source: from } : {}),
        }),
      );
      if (saved === null) return;
      toast(`${preview.package.name} ${preview.package.version} installed`);
      setPreview(null);
      setSource("");
      await installed.reload();
      onChanged();
    });

  const remove = async (name: string) => {
    const confirmed = await confirmAction({
      message: `Remove “${name}” and the agents, skills and workflows it added?`,
      confirmLabel: "Remove package",
      tone: "danger",
    });
    if (!confirmed) return;
    void run(async () => {
      await api.removePackage(name);
      toast("Package removed");
      await installed.reload();
      onChanged();
    });
  };

  return (
    <div className="stack">
      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}

      <section className="panel stack" aria-labelledby={`${id}-add`}>
        <h2 className="panel__title" id={`${id}-add`}>
          Install a package
        </h2>
        <form
          className="package-source"
          onSubmit={(e) => {
            e.preventDefault();
            if (source.trim()) review({ source: source.trim() });
          }}
        >
          <label className="field__label" htmlFor={`${id}-source`}>
            URL or GitHub path
          </label>
          <div className="package-source__row">
            <input
              id={`${id}-source`}
              className="input mono"
              value={source}
              placeholder="owner/repo:agents/reviewer.agentpkg.json"
              spellCheck={false}
              onChange={(e) => setSource(e.target.value)}
            />
            <button type="submit" className="btn" disabled={busy || !source.trim()}>
              {busy ? "Working…" : "Review"}
            </button>
          </div>
          <div className="package-source__file">
            <span className="field__hint">or</span>
            <FileButton accept=".json,application/json" disabled={busy} onPick={reviewFile}>
              Open a file from this computer
            </FileButton>
          </div>
        </form>

        {hub.data && hub.data.length > 0 && (
          <ul className="package-hub" aria-label="Community packages">
            {hub.data.map((entry) => (
              <li key={entry.url}>
                <span>
                  <strong dir="auto">{entry.name}</strong> {entry.description}
                </span>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => review({ source: entry.url })}
                >
                  Review
                </button>
              </li>
            ))}
          </ul>
        )}

        {preview && (
          <PackageReview
            info={preview.package}
            choices={<PackageChoices preview={preview} providers={providers} state={choices} />}
            unanswered={choices.unanswered(preview).length}
            isBusy={busy}
            onInstall={install}
            onCancel={() => setPreview(null)}
          />
        )}
      </section>

      <section aria-labelledby={`${id}-installed`}>
        <h2 className="section-title" id={`${id}-installed`}>
          Installed
        </h2>
        {installed.loading && !installed.data && <LoadingState label="Loading packages…" rows={2} />}
        {installed.error && !installed.data && (
          <LoadError message={installed.error} onRetry={installed.reload} />
        )}
        {installed.data?.length === 0 && (
          <div className="empty">
            <PackagePlus size={24} aria-hidden />
            <h3 className="empty__title">No packages yet</h3>
            <p>
              A package brings ready-made agents with their skills and tests. Install one above to
              see it here.
            </p>
          </div>
        )}
        {installed.data && installed.data.length > 0 && (
          <ul className="provider-list">
            {installed.data.map((pkg) => (
              <InstalledPackage
                key={pkg.name}
                info={pkg}
                providers={providers}
                onRemove={() => remove(pkg.name)}
                onGoBack={() =>
                  void run(async () => {
                    const { document } = await api.previousPackage(pkg.name);
                    choices.reset();
                    setFrom("");
                    setPreview(await api.previewPackage({ document }));
                  })
                }
                onUpdate={(source) => review({ source })}
              />
            ))}
          </ul>
        )}
      </section>

      <ExportPackage agents={agents} workflows={workflows} />
    </div>
  );
}

function PackageReview({
  info,
  choices,
  unanswered,
  isBusy,
  onInstall,
  onCancel,
}: {
  info: PackageInfo;
  choices: ReactNode;
  unanswered: number;
  isBusy: boolean;
  onInstall: () => void;
  onCancel: () => void;
}) {
  const isTrusted = info.signature === "valid";
  return (
    <div className="package-review" role="group" aria-label={`Review ${info.name}`}>
      <p className="package-review__title">
        <strong dir="auto">{info.name}</strong> {info.version}
        {info.author && <span className="field__hint"> by {info.author}</span>}
      </p>
      {info.description && <p dir="auto">{info.description}</p>}
      <p className="package-review__signature" data-status={info.signature}>
        {isTrusted ? <ShieldCheck size={15} aria-hidden /> : <ShieldAlert size={15} aria-hidden />}
        {SIGNATURE_LABEL[info.signature]}
        {info.fingerprint && (
          <span className="copy-row">
            <code>{info.fingerprint}</code>
            <CopyButton text={info.fingerprint} what="fingerprint" />
          </span>
        )}
      </p>
      {isTrusted && (
        <p className="field__hint">
          A valid signature means this key signed it. Check that the fingerprint is the author’s.
        </p>
      )}
      {info.agents.map((agent) => (
        <details key={agent.name} className="output" open>
          <summary>
            {agent.name} · {agent.role}
          </summary>
          <p className="field__hint">
            {agent.tools.length > 0 ? "Tools this agent can use:" : "This agent uses no tools."}
          </p>
          <ul className="package-tools">
            {agent.tools.map((tool) => (
              <li key={tool.name}>
                <code>{tool.name}</code>
                {tool.requires_approval && (
                  <span className="tag">
                    <Lock size={11} aria-hidden /> can change things
                  </span>
                )}
              </li>
            ))}
          </ul>
          <p className="field__hint">
            The author suggests: files {agent.recommended_permissions.files}, commands{" "}
            {agent.recommended_permissions.commands}, GitHub {agent.recommended_permissions.github}.
            Installing does not change your approval settings.
          </p>
          <p className="field__hint">Instructions:</p>
          <pre className="code-block package-text">{agent.instructions || "(none)"}</pre>
        </details>
      ))}
      {info.skills.map((skill) => (
        <details key={skill.key} className="output">
          <summary>Skill: {skill.name}</summary>
          {skill.findings.length > 0 && <SkillFindings findings={skill.findings} />}
          <pre className="code-block package-text">{skill.body}</pre>
        </details>
      ))}
      {info.workflows.length > 0 && (
        <p className="field__hint">Adds workflows: {info.workflows.map((w) => w.name).join(", ")}</p>
      )}
      {choices}
      {unanswered > 0 && (
        <p className="field__hint">{unanswered === 1 ? "One item you changed needs" : `${unanswered} items you changed need`} an
          answer above before you can install.</p>
      )}
      <div className="package-review__actions">
        <button
          type="button"
          className="btn btn--primary"
          disabled={isBusy || info.signature === "invalid" || unanswered > 0}
          onClick={onInstall}
        >
          <PackagePlus size={15} aria-hidden /> Install
        </button>
        <button type="button" className="btn" disabled={isBusy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function InstalledPackage({
  info,
  providers,
  onRemove,
  onGoBack,
  onUpdate,
}: {
  info: PackageInfo;
  providers: readonly Provider[];
  onRemove: () => void;
  onGoBack: () => void;
  onUpdate: (source: string) => void;
}) {
  const [chosen, setChosen] = useState("");
  const [isRunning, setRunning] = useState(false);
  const [results, setResults] = useState<PackageEvalResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const target = chosen || providers[0]?.id;
  const [isLooking, setLooking] = useState(false);
  const [update, setUpdate] = useState<{ version: string; source: string } | "none" | null>(null);

  const look = async () => {
    setError(null);
    setLooking(true);
    try {
      const found = await api.checkPackageUpdate(info.name);
      setUpdate(found.available ? found : "none");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLooking(false);
    }
  };
  const tests = info.agents.reduce((sum, agent) => sum + agent.evals, 0);

  const evaluate = async () => {
    if (!target) return;
    setRunning(true);
    setError(null);
    setResults(null);
    try {
      setResults(await api.runPackageEvals(info.name, target));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <li className="provider-row">
      <div>
        <div className="provider-row__name">
          {info.name} <span className="field__hint">{info.version}</span>
        </div>
        <div className="provider-row__meta">
          <span>{info.agents.map((a) => a.name).join(", ")}</span>
          <span dir="auto">{SIGNATURE_LABEL[info.signature]}</span>
        </div>
      </div>
      <div className="provider-row__actions">
        {tests > 0 && providers.length > 0 && (
          <>
            <Select
              aria-label={`Model to test ${info.name} with`}
              value={target ?? ""}
              options={providers.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) }))}
              onChange={setChosen}
            />
            <button type="button" className="btn" disabled={isRunning} onClick={() => void evaluate()}>
              <FlaskConical size={15} aria-hidden />
              {isRunning ? "Running…" : `Run ${tests} ${tests === 1 ? "test" : "tests"}`}
            </button>
          </>
        )}
        {info.has_source && (
          <button type="button" className="btn" disabled={isLooking} onClick={() => void look()}>
            {isLooking ? "Checking…" : "Check for update"}
          </button>
        )}
        {info.has_previous && (
          <button type="button" className="btn" onClick={onGoBack}>
            Go back a version
          </button>
        )}
        <button type="button" className="icon-btn" aria-label={`Remove ${info.name}`} onClick={onRemove}>
          <Trash2 size={16} aria-hidden />
        </button>
      </div>
      <div className="provider-row__result" aria-live="polite">
        <PackageNeeds missing={info.missing} />
        {error && <div dir="auto" className="notice notice--error">{error}</div>}
        {update === "none" && <p className="field__hint">This is the latest version.</p>}
        {update && update !== "none" && (
          <p>
            Version {update.version} is available.{" "}
            <button type="button" className="btn" onClick={() => onUpdate(update.source)}>
              Review it
            </button>
          </p>
        )}
        {results && (
          <ul className="package-results">
            {results.map((r) => (
              <li key={`${r.agent}-${r.name}`} data-passed={r.passed}>
                {r.passed ? <CheckCircle2 size={15} aria-hidden /> : <XCircle size={15} aria-hidden />}
                <span>
                  {r.agent}: {r.name}. {r.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

function ExportPackage({
  agents,
  workflows,
}: {
  agents: readonly Agent[];
  workflows: readonly Workflow[];
}) {
  const id = useId();
  const [agentIds, setAgentIds] = useState<string[]>([]);
  const [workflowIds, setWorkflowIds] = useState<string[]>([]);
  const [choice, setChoice] = useState<ExportChoice | null>(null);

  if (agents.length === 0) return null;
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
  const groups = [
    { label: "Workflows, with their agents", items: workflows, chosen: workflowIds, set: setWorkflowIds },
    { label: "Agents, with their skills", items: agents, chosen: agentIds, set: setAgentIds },
  ];
  const first =
    workflows.find((w) => workflowIds.includes(w.id)) ?? agents.find((a) => agentIds.includes(a.id));

  return (
    <section className="panel stack" aria-labelledby={`${id}-export`}>
      <h2 className="panel__title" id={`${id}-export`}>
        Share several at once
      </h2>
      {groups.map(
        (group) =>
          group.items.length > 0 && (
            <fieldset key={group.label} className="form-section">
              <legend className="field__label">{group.label}</legend>
              <div className="check-list">
                {group.items.map((item) => (
                  <label key={item.id} className="check">
                    <input
                      type="checkbox"
                      checked={group.chosen.includes(item.id)}
                      onChange={() => group.set((list) => toggle(list, item.id))}
                    />
                    <span dir="auto" className="check__label">{item.name}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ),
      )}
      <div>
        <button
          type="button"
          className="btn"
          disabled={!first}
          onClick={() => first && setChoice({ title: first.name, agentIds, workflowIds })}
        >
          <Download size={15} aria-hidden /> Export package
        </button>
      </div>
      <ExportDialog choice={choice} onClose={() => setChoice(null)} />
    </section>
  );
}
