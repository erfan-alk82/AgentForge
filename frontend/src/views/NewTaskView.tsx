import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { AlertCircle, Cable, Play, ShieldCheck } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Provider, Run, RunMode, Workspace } from "../api/types";
import { ContextPicker } from "../components/ContextPicker";
import { ModeToggle } from "../components/ModeToggle";
import { WorkspacePicker } from "../components/WorkspacePicker";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource, type Resource } from "../hooks/useResource";
import { takeDraft, type Draft } from "../lib/draft";

const EXAMPLES = [
  "List the files in this folder and summarize what the project is.",
  "Create a Python script hello.py that prints the current date, then run it.",
  "Find TODO comments in the source files and write them to todos.md.",
];

type Props = {
  providers: Resource<Provider[]>;
  workspaces: Resource<Workspace[]>;
  runs: readonly Run[];
  onCreated: (run: Run) => void;
};

function initialWorkspace(workspaces: readonly Workspace[], draft: Draft | null): string {
  const fromDraft = workspaces.find((w) => w.path === draft?.workspacePath);
  // The list is ordered by most recently used, so the first entry is the natural default.
  return (fromDraft ?? workspaces[0])?.id ?? "";
}

export function NewTaskView({ providers, workspaces, runs, onCreated }: Props) {
  const id = useId();
  const [draft] = useState(takeDraft);
  const [task, setTask] = useState(draft?.task ?? "");
  const [mode, setMode] = useState<RunMode>(draft?.mode ?? "single");
  const [providerId, setProviderId] = useState(draft?.providerId ?? "");
  const [workspaceId, setWorkspaceId] = useState("");
  const [agentId, setAgentId] = useState("");
  const [contextIds, setContextIds] = useState<string[]>([]);
  const agents = useResource(api.listAgents);
  const executors = (agents.data ?? []).filter((a) => a.role === "executor");
  const [error, setError] = useState<string | null>(null);
  const [isTaskInvalid, setTaskInvalid] = useState(false);
  const [isStarting, setStarting] = useState(false);
  const providerList = providers.data ?? [];
  const workspaceList = workspaces.data ?? [];
  const selectedProvider = providerList.some((p) => p.id === providerId)
    ? providerId
    : (providerList[0]?.id ?? "");
  const selectedWorkspace = workspaceList.some((w) => w.id === workspaceId)
    ? workspaceId
    : initialWorkspace(workspaceList, draft);

  const start = async () => {
    if (!task.trim()) {
      setTaskInvalid(true);
      return;
    }
    setStarting(true);
    setError(null);
    try {
      const run = await api.createRun({
        task,
        provider_id: selectedProvider,
        mode,
        workspace_id: selectedWorkspace || null,
        agent_id: mode === "single" && agentId ? agentId : null,
        context_run_ids: contextIds,
      });
      onCreated(run);
      navigate(routeHref.run(run.id));
    } catch (err) {
      setError(errorMessage(err));
      setStarting(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void start();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void start();
    }
  };

  if (providers.loading && !providers.data) {
    return (
      <div className="page" aria-busy="true">
        <div className="skeleton" style={{ width: "40%", height: 28 }} />
        <div className="skeleton" style={{ marginTop: 24, height: 200 }} />
      </div>
    );
  }

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">What should the agent do?</h1>
          <p className="page__lede">
            It works inside one folder and asks before it changes a file or runs a command.
          </p>
        </div>
      </header>

      {providers.error && !providers.data ? (
        <div className="notice notice--error" role="alert">
          <AlertCircle size={16} aria-hidden /> {providers.error}
        </div>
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
        <form className="stack" onSubmit={handleSubmit} noValidate>
          {error && (
            <div className="notice notice--error" role="alert">
              <AlertCircle size={16} aria-hidden /> {error}
            </div>
          )}
          <div className="composer">
            <label className="visually-hidden" htmlFor={`${id}-task`}>
              Task
            </label>
            <textarea
              id={`${id}-task`}
              className="textarea"
              value={task}
              onChange={(e) => {
                setTask(e.target.value);
                setTaskInvalid(false);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Describe the task in plain language…"
              aria-invalid={isTaskInvalid}
              aria-describedby={isTaskInvalid ? `${id}-task-error` : undefined}
              autoFocus
            />
            <div className="composer__bar">
              <div className="field">
                <label className="field__label" htmlFor={`${id}-provider`}>
                  Model
                </label>
                <select
                  id={`${id}-provider`}
                  className="select"
                  value={selectedProvider}
                  onChange={(e) => setProviderId(e.target.value)}
                >
                  {providerList.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.model}
                    </option>
                  ))}
                </select>
              </div>
              <WorkspacePicker
                workspaces={workspaceList}
                value={selectedWorkspace}
                onChange={setWorkspaceId}
                onCreated={() => void workspaces.reload()}
              />
              <div className="composer__agents">
                <ModeToggle value={mode} onChange={setMode} />
                {mode === "single" && executors.length > 0 && (
                  <div className="field">
                    <label className="field__label" htmlFor={`${id}-agent`}>
                      Agent
                    </label>
                    <select
                      id={`${id}-agent`}
                      className="select"
                      value={agentId}
                      onChange={(e) => setAgentId(e.target.value)}
                    >
                      <option value="">Default agent</option>
                      {executors.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
              <button type="submit" className="btn btn--primary composer__start" disabled={isStarting}>
                <Play size={16} aria-hidden /> {isStarting ? "Starting…" : "Start"}
                <kbd aria-hidden>Ctrl ↵</kbd>
              </button>
            </div>
          </div>
          <ContextPicker runs={runs} value={contextIds} onChange={setContextIds} />
          {isTaskInvalid && (
            <p className="field__error" id={`${id}-task-error`} role="alert">
              Describe the task before starting.
            </p>
          )}
          <div className="notice">
            <ShieldCheck size={16} aria-hidden />
            <span>
              Reading and searching files is automatic. Every file change and shell command waits for
              your approval, in both modes.
            </span>
          </div>
          <div>
            <h2 className="section-title">Try</h2>
            <div className="examples">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" className="chip" onClick={() => setTask(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        </form>
      )}
    </div>
  );
}
