import { useId, useState, type FormEvent } from "react";
import { CheckCircle2, GitPullRequest, Lock, Unplug, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { PasswordInput } from "../components/ui/PasswordInput";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { McpServers } from "../components/McpServers";
import { Repositories } from "../components/Repositories";
import { useResource } from "../hooks/useResource";
import { GitHubConnections } from "../components/GitHubConnections";

const TOKEN_PATH = "/settings/personal-access-tokens/new";

export function IntegrationsView() {
  const id = useId();
  const status = useResource(api.githubStatus);
  const tools = useResource(api.listTools);
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);
  const github = status.data;
  const githubTools = (tools.data ?? []).filter((t) => t.integration === "github");

  const connect = async (event: FormEvent) => {
    event.preventDefault();
    if (token.trim().length < 10) {
      setError("Paste a GitHub personal access token.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.githubConnect(token.trim());
      setToken("");
      await status.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const disconnect = async () => {
    const confirmed = await confirmAction({
      message: "Disconnect GitHub? The saved token is deleted from AgentForge.",
      confirmLabel: "Disconnect GitHub",
      tone: "danger",
    });
    if (!confirmed) return;
    try {
      await api.githubDisconnect();
      toast("GitHub disconnected");
      await status.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="page page--integrations">
      <header className="page__header">
        <div>
          <h1 className="page__title">Integrations</h1>
          <p className="page__lede">
            Services agents can work with, on your behalf and with your approval.
          </p>
        </div>
      </header>

      <section className="panel stack" aria-labelledby={`${id}-gh`}>
        <div className="integration__head">
          <GitPullRequest size={22} aria-hidden />
          <h2 className="panel__title integration__title" id={`${id}-gh`}>
            GitHub
          </h2>
          {github?.connected && (
            <span className="badge" data-status="completed">
              <CheckCircle2 size={12} aria-hidden /> Connected as {github.login}
            </span>
          )}
        </div>
        <p className="page__lede">
          Agents can read repositories, issues and pull requests, clone and push branches, and open
          issues and pull requests. Anything that changes GitHub waits for your approval.
        </p>

        {status.loading && !github && <p className="working">Checking connection…</p>}
        {error && (
          <div className="notice notice--error" role="alert">
            <XCircle size={16} aria-hidden /> {error}
          </div>
        )}

        {github && !github.connected && (
          <form className="stack" onSubmit={connect} noValidate>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-token`}>
                Personal access token
              </label>
              <PasswordInput
                id={`${id}-token`}
                className="input mono"
                autoComplete="off"
                spellCheck={false}
                value={token}
                onChange={(e) => setToken(e.target.value)}
                aria-describedby={`${id}-token-hint`}
              />
              <span className="field__hint" id={`${id}-token-hint`}>
                Prefer a fine-grained token limited to the repositories the agent may touch
                (Contents, Issues and Pull requests: read and write).{" "}
                <a href={`${github.url ?? "https://github.com"}${TOKEN_PATH}`} target="_blank" rel="noopener noreferrer">
                  Create one on GitHub
                </a>
                . It is stored on this machine only and never shown to models.
              </span>
            </div>
            <div className="form-actions">
              <button type="submit" className="btn btn--primary" disabled={isSaving} aria-busy={isSaving}>
                {isSaving ? "Checking…" : "Connect GitHub"}
              </button>
            </div>
          </form>
        )}

        {github?.connected && (
          <div className="form-actions">
            <span className="field__hint mono">
              {github.token_hint ? `Token ${github.token_hint}` : "Through the GitHub App"}
            </span>
            <button type="button" className="btn btn--danger" onClick={() => void disconnect()}>
              <Unplug size={16} aria-hidden /> Disconnect
            </button>
          </div>
        )}

        {githubTools.length > 0 && (
          <div>
            <h3 className="section-title">Agent tools</h3>
            <ul className="tool-list">
              {githubTools.map((tool) => (
                <li key={tool.name}>
                  <span className="mono">{tool.name}</span>
                  <span className="field__hint">{tool.description}</span>
                  {tool.requires_approval && (
                    <span className="toolset__tag">
                      <Lock size={11} aria-hidden /> approval
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
      {github?.connected && <GitHubConnections />}

      {github?.connected && <Repositories />}

      <McpServers />
    </div>
  );
}
