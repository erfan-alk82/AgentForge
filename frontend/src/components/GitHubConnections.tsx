import { useId, useState, type FormEvent } from "react";
import { api, errorMessage } from "../api/client";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { LoadError } from "./States";
import { PasswordInput } from "./ui/PasswordInput";
import { Select } from "./ui/Select";

/** GitHub takes the manifest only as a form post from the browser. */
function postToGitHub(action: string, manifest: string) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = action;
  const field = document.createElement("input");
  field.type = "hidden";
  field.name = "manifest";
  field.value = manifest;
  form.append(field);
  document.body.append(form);
  form.submit();
}

/** More accounts, a GitHub App, and which repository uses which. */
export function GitHubConnections() {
  const id = useId();
  const found = useResource(api.listConnections);
  const repos = useResource(api.listRepositories);
  const [name, setName] = useState("");
  const [token, setToken] = useState("");
  const [organization, setOrganization] = useState("");
  const [installations, setInstallations] = useState<{ id: number; account: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  const step = async (action: () => Promise<void>) => {
    setError(null);
    try {
      await action();
      await found.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };
  const add = (event: FormEvent) => {
    event.preventDefault();
    void step(async () => {
      await api.addConnection(name.trim(), token.trim());
      setName("");
      setToken("");
    });
  };
  const remove = async (connection: string) => {
    const confirmed = await confirmAction({
      message:
        `Remove “${connection}”? Its key is deleted here; delete it on GitHub too. ` +
        "Repositories that use it have no access until you choose another connection.",
      confirmLabel: "Remove connection",
      tone: "danger",
    });
    if (confirmed) await step(() => api.removeConnection(connection));
  };

  const forgetApp = async () => {
    const confirmed = await confirmAction({
      message:
        "Forget the GitHub App? Its private key and every connection through it are removed " +
        "here. Delete the app on GitHub too.",
      confirmLabel: "Forget app",
      tone: "danger",
    });
    if (confirmed) await step(() => api.forgetApp());
  };

  if (found.error && !found.data) {
    return <LoadError message={found.error} onRetry={() => void found.reload()} />;
  }
  const data = found.data;
  if (!data?.connections) return null;
  const choices = [
    { value: "", label: "Default connection" },
    ...data.connections.map((c) => ({ value: c.name, label: `${c.name} (${c.login})` })),
    // A removed connection stays chosen, without access, until someone picks another.
    ...[...new Set(Object.values(data.repos))]
      .filter((name) => !data.connections.some((c) => c.name === name))
      .map((name) => ({ value: name, label: `${name} (removed: no access)` })),
  ];

  return (
    <details className="panel disclosure">
      <summary>More connections and GitHub App</summary>
      <div className="stack">
        {error && (
          <div className="notice notice--error" role="alert">
            {error}
          </div>
        )}
        <ul className="tool-list">
          {data.connections.map((c) => (
            <li key={c.name} className="form-actions">
              <span>
                {c.name}: {c.login} ({c.kind === "app" ? "GitHub App" : "token"})
              </span>
              <button type="button" className="btn btn--ghost" onClick={() => void remove(c.name)}>
                Remove
              </button>
            </li>
          ))}
        </ul>
        <form className="stack" onSubmit={add} aria-label="Add a connection">
          <label className="field">
            <span className="field__label">Connection name</span>
            <input dir="auto" className="input" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <div className="field">
            <label className="field__label" htmlFor={`${id}-token`}>
              Token of the other account
            </label>
            <PasswordInput
              id={`${id}-token`}
              className="input mono"
              autoComplete="off"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          </div>
          <div className="form-actions">
            <button type="submit" className="btn" disabled={!name.trim() || !token.trim()}>
              Add connection
            </button>
          </div>
        </form>
        {(repos.data?.repos ?? []).map((r) => (
          <label className="field" key={r.repo}>
            <span className="field__label mono">{r.repo} uses</span>
            <Select
              value={data.repos[r.repo.toLowerCase()] ?? ""}
              options={choices}
              onChange={(value) => void step(() => api.useConnection(r.repo, value || null))}
            />
          </label>
        ))}
        <h3 className="section-title">GitHub App</h3>
        <p className="field__hint">
          {data.app
            ? "Install the app on your repositories, then choose the installation to use."
            : "GitHub creates an app for this installation. Its changes appear as the app."}
        </p>
        {!data.app && (
          <label className="field">
            <span className="field__label">Organization (empty: your own account)</span>
            <input dir="auto"
              className="input"
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
            />
          </label>
        )}
        <div className="form-actions">
          {!data.app ? (
            <button
              type="button"
              className="btn"
              onClick={() =>
                void step(async () => {
                  const app = await api.startApp(window.location.origin, organization.trim());
                  postToGitHub(app.action, app.manifest);
                })
              }
            >
              Create GitHub App
            </button>
          ) : (
            <>
              <a
                className="btn"
                href={`${data.app.url}/installations/new`}
                target="_blank"
                rel="noreferrer"
              >
                Install the app
              </a>
              <button
                type="button"
                className="btn"
                onClick={() =>
                  void step(async () => setInstallations(await api.appInstallations()))
                }
              >
                Show installations
              </button>
              <button type="button" className="btn btn--ghost" onClick={() => void forgetApp()}>
                Forget app
              </button>
            </>
          )}
        </div>
        {installations.map((i) => (
          <div className="form-actions" key={i.id}>
            <span>{i.account}</span>
            {(["default", i.account] as const).map((target) => (
              <button
                key={target}
                type="button"
                className="btn"
                onClick={() =>
                  void step(async () => {
                    await api.useInstallation(i.id, target);
                    toast("Connected through the app");
                  })
                }
              >
                {target === "default" ? "Use by default" : "Add as a connection"}
              </button>
            ))}
          </div>
        ))}
        <Webhook />
      </div>
    </details>
  );
}

/** Optional: GitHub says when something changed, instead of only being asked. */
function Webhook() {
  const id = useId();
  const state = useResource(api.webhookState);
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = async (value: string | null) => {
    setError(null);
    try {
      await api.setWebhook(value);
      setSecret("");
      await state.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };
  return (
    <form
      className="stack"
      aria-label="Webhooks"
      onSubmit={(e) => {
        e.preventDefault();
        void save(secret.trim());
      }}
    >
      <h3 className="section-title">Webhooks (optional)</h3>
      <p className="field__hint">
        Only if GitHub can reach this installation. Add a webhook to the repository with the address
        <span className="mono"> {window.location.origin}/api/v1/webhooks/github</span>, content type
        JSON and the same secret. {state.data?.enabled ? "They are on." : "They are off."}
      </p>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-secret`}>
          Webhook secret (16 characters or more)
        </label>
        <PasswordInput
          id={`${id}-secret`}
          className="input mono"
          autoComplete="off"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
        />
      </div>
      <div className="form-actions">
        <button type="submit" className="btn" disabled={secret.trim().length < 16}>
          Save secret
        </button>
        {state.data?.enabled && (
          <button type="button" className="btn btn--ghost" onClick={() => void save(null)}>
            Turn webhooks off
          </button>
        )}
      </div>
    </form>
  );
}
