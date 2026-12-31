import { useId, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent } from "react";
import {
  AlertCircle,
  ArrowRight,
  Cable,
  ChevronDown,
  Play,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import type {
  IssueRef,
  Permissions,
  Provider,
  Run,
  RunMode,
  Skill,
  Workflow,
  Workspace,
} from "../api/types";
import { ModeToggle } from "../components/ModeToggle";
import { PermissionsPicker, permissionSummary } from "../components/PermissionsPicker";
import { RunnerPicker } from "../components/RunnerPicker";
import { Switch } from "../components/Switch";
import { IssuePicker } from "../components/IssuePicker";
import { addUploads, TaskAttachments, type Upload } from "../components/TaskAttachments";
import { WorkspacePicker } from "../components/WorkspacePicker";
import { LoadError } from "../components/States";
import { Select } from "../components/ui/Select";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource, type Resource } from "../hooks/useResource";
import { takeDraft, type Draft } from "../lib/draft";
import { forget, useKeptState, writeKept } from "../lib/persist";
import { runOrder } from "../lib/workflow";
import { modelLabel } from "../lib/format";

const EXAMPLES = [
  "List the files in this folder and summarize what the project is.",
  "Create a Python script hello.py that prints the current date, then run it.",
  "Find TODO comments in the source files and write them to todos.md.",
];
const PREFS_KEY = "agentforge.newTask";
const MAX_TASK_SKILLS = 8;
// Unfinished-form fields kept while you visit other pages (see lib/persist).
const KEPT_FIELDS = [
  "task",
  "issues",
  "mode",
  "providerId",
  "workspaceId",
  "agentId",
  "workflowId",
  "skills",
  "context",
  "files",
  "uploads",
  "permissions",
] as const;
const kept = (field: (typeof KEPT_FIELDS)[number]) => `newTask.${field}`;
const DEFAULT_PERMISSIONS: Permissions = { files: "ask", commands: "ask", github: "ask" };

type Props = {
  providers: Resource<Provider[]>;
  workspaces: Resource<Workspace[]>;
  runs: readonly Run[];
  onCreated: (run: Run) => void;
};

/** Last choices, remembered per browser so the form opens the way it was left. */
type Prefs = Partial<{
  mode: RunMode;
  providerId: string;
  workspaceId: string;
  agentId: string;
  workflowId: string;
}>;

function readPrefs(): Prefs {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(PREFS_KEY) ?? "{}");
    return value && typeof value === "object" ? (value as Prefs) : {};
  } catch {
    return {};
  }
}

function writePrefs(prefs: Prefs): void {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // Optional convenience; ignore unavailable storage.
  }
}

/** `#/?workspace=<id>` (from "New task here") preselects a workspace. */
function workspaceFromHash(): string | undefined {
  const query = window.location.hash.split("?")[1];
  return query ? (new URLSearchParams(query).get("workspace") ?? undefined) : undefined;
}

/** The first id that exists in `items`, else the first item. */
function pick(items: readonly { id: string }[], ...wanted: (string | undefined)[]): string {
  for (const id of wanted) {
    if (id && items.some((item) => item.id === id)) return id;
  }
  return items[0]?.id ?? "";
}

export function NewTaskView({ providers, workspaces, runs, onCreated }: Props) {
  const id = useId();
  // A one-shot draft ("Run again", "Make it a task") or a "New task here" link
  // replaces whatever was kept from an unfinished form.
  const [draft] = useState<Draft | null>(() => {
    const incoming = takeDraft();
    if (incoming) {
      writeKept(kept("task"), incoming.task);
      writeKept(kept("mode"), incoming.mode);
      writeKept(kept("issues"), incoming.issues ?? []);
      if (incoming.providerId) writeKept(kept("providerId"), incoming.providerId);
      // Let the draft's folder (matched by path below) win over a kept choice.
      if (incoming.workspacePath) writeKept(kept("workspaceId"), "");
    }
    const linked = workspaceFromHash();
    if (linked) writeKept(kept("workspaceId"), linked);
    return incoming;
  });
  const [prefs] = useState(readPrefs);
  const [task, setTask] = useKeptState(kept("task"), "");
  const [issues, setIssues] = useKeptState<IssueRef[]>(kept("issues"), []);
  const [mode, setMode] = useKeptState<RunMode>(kept("mode"), prefs.mode ?? "single");
  const [providerId, setProviderId] = useKeptState(kept("providerId"), prefs.providerId ?? "");
  const [workspaceId, setWorkspaceId] = useKeptState(kept("workspaceId"), prefs.workspaceId ?? "");
  const [agentId, setAgentId] = useKeptState(kept("agentId"), prefs.agentId ?? "");
  const [workflowId, setWorkflowId] = useKeptState(kept("workflowId"), prefs.workflowId ?? "");
  const [skillIds, setSkillIds] = useKeptState<string[]>(kept("skills"), []);
  const [contextIds, setContextIds] = useKeptState<string[]>(kept("context"), []);
  const [files, setFiles] = useKeptState<string[]>(kept("files"), []);
  // Uploads can be large: kept in memory only, never in sessionStorage.
  const [uploads, setUploads] = useKeptState<Upload[]>(kept("uploads"), [], { memoryOnly: true });
  const [permissions, setPermissions] = useKeptState<Permissions | null>(kept("permissions"), null);
  const defaults = useResource(api.getPermissions);
  const [isDragging, setDragging] = useState(false);
  const agents = useResource(api.listAgents);
  const workflows = useResource(api.listWorkflows);
  const skills = useResource(api.listSkills);
  const [error, setError] = useState<string | null>(null);
  const [isTaskInvalid, setTaskInvalid] = useState(false);
  const [isStarting, setStarting] = useState(false);
  const taskRef = useRef<HTMLTextAreaElement>(null);

  const providerList = providers.data ?? [];
  const workspaceList = workspaces.data ?? [];
  const executors = (agents.data ?? []).filter((a) => a.role === "executor");
  const flowList = workflows.data ?? [];
  const selectedProvider = pick(providerList, providerId);
  const draftWorkspace = workspaceList.find((w) => w.path === draft?.workspacePath)?.id;
  const selectedWorkspace = pick(
    workspaceList,
    workspaceId,
    draftWorkspace,
    workspaceList.find((w) => w.is_default)?.id,
  );
  const selectedAgent = executors.some((a) => a.id === agentId) ? agentId : "";
  const selectedFlow = pick(flowList, workflowId, flowList.find((w) => w.is_default)?.id);
  const [runnerId, setRunnerId] = useState("");
  const flow = flowList.find((w) => w.id === selectedFlow);
  const [worker, setWorker] = useState("");
  const workers = useResource(api.listWorkers);
  const usableWorkers = (workers.data ?? []).filter((w) => w.enabled && w.installed);

  const start = async () => {
    // Ctrl+Enter gets here without the button, which is what is disabled while starting.
    if (isStarting) return;
    if (!task.trim()) {
      setTaskInvalid(true);
      taskRef.current?.focus();
      return;
    }
    setStarting(true);
    setError(null);
    writePrefs({
      mode,
      providerId: selectedProvider,
      workspaceId: selectedWorkspace,
      agentId: selectedAgent,
      workflowId: selectedFlow,
    });
    try {
      const run = await api.createRun({
        task,
        provider_id: selectedProvider,
        mode,
        workspace_id: selectedWorkspace || null,
        agent_id: mode === "single" && selectedAgent ? selectedAgent : null,
        workflow_id: mode === "team" && selectedFlow ? selectedFlow : null,
        skills: skillIds,
        ...(issues.length ? { issues } : {}),
        context_run_ids: contextIds,
        files,
        uploads: uploads.map(({ name, content_base64 }) => ({ name, content_base64 })),
        permissions,
        ...(runnerId ? { runner_id: runnerId } : {}),
        ...(mode === "single" && worker ? { worker } : {}),
      });
      // The form is done: start the next task from a clean slate.
      for (const field of KEPT_FIELDS) forget(kept(field));
      onCreated(run);
      navigate(routeHref.run(run.id));
    } catch (err) {
      setError(errorMessage(err));
      setStarting(false);
    }
  };

  const effective = permissions ?? defaults.data ?? DEFAULT_PERMISSIONS;
  const asksForEverything = Object.values(effective).every((level) => level === "ask");

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void start();
  };

  const handleDrop = async (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!event.dataTransfer.files.length) return;
    const result = await addUploads(uploads, Array.from(event.dataTransfer.files));
    setUploads(result.uploads);
    if (result.error) setError(result.error);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void start();
    }
  };

  if (providers.loading && !providers.data) {
    return (
      <div className="page page--wide" aria-busy="true">
        <div className="skeleton" style={{ width: "40%", height: 28 }} />
        <div className="skeleton" style={{ marginTop: 24, height: 280 }} />
      </div>
    );
  }

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">What should the agents do?</h1>
          <p className="page__lede">
            Describe the work. The agents stay inside the one folder you choose.
          </p>
        </div>
      </header>

      {providers.error && !providers.data ? (
        <LoadError message={providers.error} onRetry={providers.reload} />
      ) : providerList.length === 0 ? (
        <div className="empty">
          <h2 className="empty__title">Connect a model first</h2>
          <p>
            Add an API key for OpenAI, Anthropic, DeepSeek, OpenRouter or Groq — or point AgentForge
            at a local Ollama or LM Studio server.
          </p>
          <a className="btn btn--primary" href={routeHref.providers}>
            <Cable size={16} aria-hidden /> Connect a provider
          </a>
        </div>
      ) : (
        <form className="new-task" onSubmit={handleSubmit} noValidate>
          <div className="new-task__main">
            <div
              className="composer"
              data-dragging={isDragging}
              onDragOver={(e) => {
                if (!e.dataTransfer.types.includes("Files")) return;
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
              }}
              onDrop={(e) => void handleDrop(e)}
            >
              <label className="visually-hidden" htmlFor={`${id}-task`}>
                Task
              </label>
              <textarea
                ref={taskRef}
                id={`${id}-task`}
                className="textarea new-task__input"
                value={task}
                onChange={(e) => {
                  setTask(e.target.value);
                  setTaskInvalid(false);
                }}
                onKeyDown={handleKeyDown}
                placeholder="Describe the task in plain language…"
                aria-invalid={isTaskInvalid}
                aria-describedby={isTaskInvalid ? `${id}-task-error` : `${id}-task-hint`}
                autoFocus
              />
              <p className="new-task__hint" id={`${id}-task-hint`}>
                <ShieldCheck size={14} aria-hidden />{" "}
                {asksForEverything
                  ? "Reading files is automatic; every change and command waits for your approval."
                  : `Approvals for this task: ${permissionSummary(effective)}.`}
              </p>
              <IssuePicker issues={issues} onChange={setIssues} />
              <TaskAttachments
                workspace={workspaceList.find((w) => w.id === selectedWorkspace)}
                runs={runs}
                files={files}
                onFilesChange={setFiles}
                uploads={uploads}
                onUploadsChange={setUploads}
                contextIds={contextIds}
                onContextChange={setContextIds}
              />
            </div>
            {isTaskInvalid && (
              <p className="field__error" id={`${id}-task-error`} role="alert">
                Describe the task before starting.
              </p>
            )}
            {/* An example replaces the text, so they are offered only while there is none. */}
            {!task.trim() && (
              <div>
                <h2 className="section-title">Try</h2>
                <div className="examples">
                  {EXAMPLES.map((example) => (
                    <button
                      key={example}
                      type="button"
                      className="chip"
                      onClick={() => setTask(example)}
                    >
                      {example}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <aside className="new-task__setup" aria-label="Task setup">
            <section className="setup-step" aria-labelledby={`${id}-where`}>
              <h2 className="setup-step__title" id={`${id}-where`}>
                <span className="setup-step__n" aria-hidden>
                  1
                </span>
                Where
              </h2>
              <WorkspacePicker
                workspaces={workspaceList}
                value={selectedWorkspace}
                onChange={(id) => {
                  setWorkspaceId(id);
                  // Picked files belong to the previous folder.
                  setFiles([]);
                }}
                onCreated={() => void workspaces.reload()}
              />
            </section>

            <section className="setup-step" aria-labelledby={`${id}-who`}>
              <h2 className="setup-step__title" id={`${id}-who`}>
                <span className="setup-step__n" aria-hidden>
                  2
                </span>
                Who
              </h2>
              <ModeToggle value={mode} onChange={setMode} />
              <div className="setup-step__slot">
                {mode === "single" ? (
                  <div className="field">
                    <label className="field__label" htmlFor={`${id}-agent`}>
                      Agent
                    </label>
                    <Select
                      id={`${id}-agent`}
                      value={selectedAgent}
                      options={[
                        { value: "", label: "Default agent" },
                        ...executors.map((a) => ({ value: a.id, label: a.name })),
                      ]}
                      onChange={setAgentId}
                    />
                  </div>
                ) : (
                  <div className="field">
                    <label className="field__label" htmlFor={`${id}-flow`}>
                      Workflow
                    </label>
                    <Select
                      id={`${id}-flow`}
                      value={selectedFlow}
                      options={
                        flowList.length === 0
                          ? [{ value: "", label: "Classic team" }]
                          : flowList.map((w) => ({
                              value: w.id,
                              label: `${w.name}${w.is_default ? " (default)" : ""}`,
                            }))
                      }
                      onChange={setWorkflowId}
                      disabled={flowList.length === 0}
                    />
                    {flow && <FlowSummary flow={flow} agents={agents.data ?? []} />}
                  </div>
                )}
              </div>
              {mode === "single" && usableWorkers.length > 0 && (
                <div className="field">
                  <label className="field__label" htmlFor={`${id}-worker`}>
                    Worker
                  </label>
                  <Select
                    id={`${id}-worker`}
                    value={worker}
                    options={[
                      { value: "", label: "Built-in agent" },
                      ...usableWorkers.map((w) => ({ value: w.id, label: w.label })),
                    ]}
                    onChange={setWorker}
                    aria-describedby={`${id}-worker-hint`}
                  />
                  <span className="field__hint" id={`${id}-worker-hint`}>
                    {usableWorkers.find((w) => w.id === worker)?.requires ??
                      "An external CLI asks before it starts and isn't sandboxed."}
                  </span>
                </div>
              )}
              <div className="field">
                <label className="field__label" htmlFor={`${id}-provider`}>
                  Model
                </label>
                <Select
                  id={`${id}-provider`}
                  value={selectedProvider}
                  options={providerList.map((p) => ({
                    value: p.id,
                    label: modelLabel(p.name, p.model),
                  }))}
                  onChange={setProviderId}
                  aria-describedby={`${id}-provider-hint`}
                />
                <span className="field__hint" id={`${id}-provider-hint`}>
                  Used by agents that have no model of their own.
                </span>
              </div>
            </section>

            <section className="setup-step" aria-labelledby={`${id}-extras`}>
              <h2 className="setup-step__title" id={`${id}-extras`}>
                <span className="setup-step__n" aria-hidden>
                  3
                </span>
                Skills <span className="field__hint">· optional</span>
              </h2>
              <SkillPicker skills={skills.data ?? []} value={skillIds} onChange={setSkillIds} />
            </section>

            <section className="setup-step" aria-labelledby={`${id}-approvals`}>
              <h2 className="setup-step__title" id={`${id}-approvals`}>
                <span className="setup-step__n" aria-hidden>
                  4
                </span>
                Approvals
              </h2>
              <Switch
                isChecked={permissions !== null}
                onChange={(on) => setPermissions(on ? (defaults.data ?? DEFAULT_PERMISSIONS) : null)}
                label="Customize for this task"
                description={
                  permissions
                    ? "Only this task; your defaults stay as they are."
                    : `Defaults: ${permissionSummary(defaults.data ?? DEFAULT_PERMISSIONS)}.`
                }
              />
              {permissions ? (
                <PermissionsPicker value={permissions} onChange={setPermissions} isCompact />
              ) : (
                <a className="field__hint" href={routeHref.settings}>
                  Change the defaults in Settings
                </a>
              )}
            </section>

            {/* Next to the button: on a phone the top of the form is far off screen. */}
            {error && (
              <div className="notice notice--error" role="alert">
                <AlertCircle size={16} aria-hidden /> {error}
              </div>
            )}
            <button
              type="submit"
              className="btn btn--primary new-task__start"
              disabled={isStarting}
              aria-busy={isStarting}
            >
              <Play size={16} aria-hidden /> {isStarting ? "Starting…" : "Start task"}
              <kbd aria-hidden>Ctrl ↵</kbd>
            </button>
            <RunnerPicker value={runnerId} onChange={setRunnerId} />
          </aside>
        </form>
      )}
    </div>
  );
}

function FlowSummary({
  flow,
  agents,
}: {
  flow: Workflow;
  agents: readonly { id: string; name: string }[];
}) {
  const order = runOrder(flow.nodes, flow.edges) ?? flow.nodes.map((n) => n.id);
  const nameOf = (nodeId: string) => {
    const node = flow.nodes.find((n) => n.id === nodeId);
    return agents.find((a) => a.id === node?.agent_id)?.name ?? "Agent";
  };
  return (
    <p className="flow-summary">
      <span className="visually-hidden">Runs in this order: </span>
      {order.map((nodeId, index) => (
        <span key={nodeId} className="flow-summary__step">
          {index > 0 && <ArrowRight size={12} aria-hidden />}
          {nameOf(nodeId)}
        </span>
      ))}
      {flow.delegation && <span className="tag">delegation on</span>}
    </p>
  );
}

function SkillPicker({
  skills,
  value,
  onChange,
}: {
  skills: readonly Skill[];
  value: readonly string[];
  onChange: (ids: string[]) => void;
}) {
  if (skills.length === 0) {
    return (
      <p className="field__hint">
        <Sparkles size={13} aria-hidden /> No skills yet. <a href={routeHref.skills}>Add skills</a>{" "}
        to guide the agents on a task.
      </p>
    );
  }
  const isFull = value.length >= MAX_TASK_SKILLS;
  return (
    <details className="skill-picker" open={value.length > 0}>
      <summary className="skill-picker__summary">
        <Sparkles size={14} aria-hidden />
        <span className="skill-picker__label">Apply skills to this task</span>
        {value.length > 0 && <span className="count">{value.length}</span>}
        <ChevronDown size={16} aria-hidden className="skill-picker__chevron" />
      </summary>
      {isFull && (
        <p className="field__hint" role="status">
          {MAX_TASK_SKILLS} is the most for one task. Untick one to choose another.
        </p>
      )}
      <div className="check-list">
        {skills.map((skill) => {
          const isOn = value.includes(skill.id);
          return (
            <label key={skill.id} className="check" data-disabled={!isOn && isFull}>
              <input
                type="checkbox"
                checked={isOn}
                disabled={!isOn && isFull}
                onChange={() =>
                  onChange(isOn ? value.filter((v) => v !== skill.id) : [...value, skill.id])
                }
              />
              <span dir="auto" className="check__label">{skill.name}</span>
              <span dir="auto" className="check__hint">{skill.description}</span>
            </label>
          );
        })}
      </div>
    </details>
  );
}
