import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { AlertCircle, Cable, Play, ShieldCheck } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Provider, Run } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import type { Resource } from "../hooks/useResource";

const EXAMPLES = [
  "List the files in this folder and summarize what the project is.",
  "Create a Python script hello.py that prints the current date, then run it.",
  "Find TODO comments in the source files and write them to todos.md.",
];

type Props = {
  providers: Resource<Provider[]>;
  defaultWorkspace: string | undefined;
  onCreated: (run: Run) => void;
};

export function NewTaskView({ providers, defaultWorkspace, onCreated }: Props) {
  const id = useId();
  const [task, setTask] = useState("");
  const [providerId, setProviderId] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isTaskInvalid, setTaskInvalid] = useState(false);
  const [isStarting, setStarting] = useState(false);
  const list = providers.data ?? [];
  const selectedProvider = providerId || list[0]?.id || "";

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
        workspace: workspace.trim() || null,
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
            It works inside one folder on your computer and asks before it writes a file or runs a
            command.
          </p>
        </div>
      </header>

      {providers.error && !providers.data ? (
        <div className="notice notice--error" role="alert">
          <AlertCircle size={16} aria-hidden /> {providers.error}
        </div>
      ) : list.length === 0 ? (
        <div className="empty">
          <h2 className="empty__title">Connect a model first</h2>
          <p>
            Add an API key for OpenAI, Anthropic, OpenRouter or Groq — or point AgentForge at a local
            Ollama or LM Studio server.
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
                  {list.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.model}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-workspace`}>
                  Workspace folder
                </label>
                <input
                  id={`${id}-workspace`}
                  className="input mono"
                  value={workspace}
                  onChange={(e) => setWorkspace(e.target.value)}
                  placeholder={defaultWorkspace ?? "Absolute path, e.g. D:\\projects\\demo"}
                  spellCheck={false}
                  autoComplete="off"
                />
              </div>
              <button type="submit" className="btn btn--primary" disabled={isStarting}>
                <Play size={16} aria-hidden /> {isStarting ? "Starting…" : "Start"}
                <kbd aria-hidden>Ctrl ↵</kbd>
              </button>
            </div>
          </div>
          {isTaskInvalid && (
            <p className="field__error" id={`${id}-task-error`} role="alert">
              Describe the task before starting.
            </p>
          )}
          <div className="notice">
            <ShieldCheck size={16} aria-hidden />
            <span>
              Reading files is automatic. Every file write and shell command waits for your approval.
              Leave the folder empty to use the default workspace.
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
