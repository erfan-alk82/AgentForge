import { useId, useRef, useState, type FormEvent } from "react";
import { CheckCircle2, ExternalLink, GitPullRequest, KeyRound, Lock, Unplug } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import type { GitHubStatus, ToolInfo } from "../../api/types";
import type { Resource } from "../../hooks/useResource";
import { confirmAction } from "../../lib/confirm";
import { expiryInWords } from "../../lib/repositories";
import { toast } from "../../lib/toast";
import { LoadError, LoadingState } from "../States";
import { PasswordInput } from "../ui/PasswordInput";

const TOKEN_PATH = "/settings/personal-access-tokens/new";
const MIN_TOKEN = 10;

/** What a fine-grained token needs, in GitHub's own words, and what each is for. */
const PERMISSIONS: readonly [name: string, level: string, use: string][] = [
  ["Contents", "Read and write", "clone, and push branches"],
  ["Issues", "Read and write", "read, comment on and open issues"],
  ["Pull requests", "Read and write", "open them and read reviews"],
  ["Checks", "Read", "see and fix failing checks"],
];

type Props = {
  status: Resource<GitHubStatus>;
  tools: readonly ToolInfo[];
  /** When the token ends, if a check of a repository has said so. */
  expires: string | null;
  /** After the token changed: whatever was read with the old one is out of date. */
  onChanged: () => Promise<unknown>;
};

/** The GitHub account agents work with: connect it, replace its token, or disconnect. */
export function GitHubAccount({ status, tools, expires, onChanged }: Props) {
  const id = useId();
  const replaceRef = useRef<HTMLButtonElement>(null);
  const [isReplacing, setReplacing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const github = status.data;
  const expiry = expires ? expiryInWords(expires) : null;

  const closeForm = () => {
    setReplacing(false);
    replaceRef.current?.focus();
  };
  const connected = async () => {
    closeForm();
    toast(github?.connected ? "GitHub token replaced" : "GitHub connected");
    await onChanged();
  };
  const disconnect = async () => {
    const confirmed = await confirmAction({
      message: github?.token_hint
        ? "Disconnect GitHub? The saved token is deleted from AgentForge. Connected repositories keep their settings."
        : "Disconnect GitHub? The app’s token is revoked, and its private key is deleted here when no other connection uses it. Connected repositories keep their settings.",
      confirmLabel: "Disconnect GitHub",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await api.githubDisconnect();
      setReplacing(false);
      toast("GitHub disconnected");
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="panel stack" aria-labelledby={`${id}-title`}>
      <div className="integration__head">
        <GitPullRequest size={22} aria-hidden />
        <h2 className="panel__title integration__title" id={`${id}-title`}>
          GitHub
        </h2>
        {github?.connected && (
          <>
            <span className="badge" data-status="completed">
              <CheckCircle2 size={12} aria-hidden /> Connected as {github.login}
            </span>
            <div className="integration__actions">
              {/* Stays while open: otherwise Disconnect would slide under the pointer. */}
              <button
                ref={replaceRef}
                type="button"
                className="btn"
                aria-expanded={isReplacing}
                onClick={() => setReplacing(!isReplacing)}
              >
                <KeyRound size={14} aria-hidden /> Replace token
              </button>
              <button type="button" className="btn btn--danger" onClick={() => void disconnect()}>
                <Unplug size={14} aria-hidden /> Disconnect
              </button>
            </div>
          </>
        )}
      </div>

      {status.loading && !github && <LoadingState label="Checking the connection…" rows={1} />}
      {status.error && !github && <LoadError message={status.error} onRetry={status.reload} />}
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}

      {github?.connected && (
        <p className="field__hint">
          {github.token_hint ? (
            <>
              Token <span className="mono">{github.token_hint}</span>
            </>
          ) : (
            "Through the GitHub App"
          )}
          {expiry && (
            <>
              {" · "}
              <span dir="auto" className="token-expiry" data-soon={expiry.isSoon}>
                {expiry.text}
              </span>
            </>
          )}
        </p>
      )}
      {github && !github.connected && (
        <p className="page__lede">
          Agents can work on issues, push branches and open pull requests. What changes GitHub waits
          for your approval.
        </p>
      )}
      {github && (!github.connected || isReplacing) && (
        <TokenForm
          url={github.url ?? "https://github.com"}
          isReplacing={isReplacing}
          onSaved={connected}
          onCancel={closeForm}
        />
      )}

      {tools.length > 0 && (
        <details className="disclosure">
          <summary>
            What agents can do with GitHub ({tools.length} {tools.length === 1 ? "tool" : "tools"})
          </summary>
          <ul className="tool-list">
            {tools.map((tool) => (
              <li key={tool.name}>
                <span className="mono">{tool.name}</span>
                <span dir="auto" className="field__hint">{tool.description}</span>
                {tool.requires_approval && (
                  <span className="toolset__tag">
                    <Lock size={11} aria-hidden /> approval
                  </span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

type TokenFormProps = {
  url: string;
  isReplacing: boolean;
  onSaved: () => Promise<void>;
  onCancel: () => void;
};

function TokenForm({ url, isReplacing, onSaved, onCancel }: TokenFormProps) {
  const id = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  const fail = (message: string) => {
    setError(message);
    formRef.current?.querySelector("input")?.focus();
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (token.trim().length < MIN_TOKEN) return fail("Paste a GitHub personal access token.");
    setSaving(true);
    setError(null);
    try {
      await api.githubConnect(token.trim());
      await onSaved();
    } catch (err) {
      fail(errorMessage(err));
      setSaving(false);
    }
  };

  return (
    <form ref={formRef} className="token-steps" onSubmit={(event) => void save(event)} noValidate>
      <ol>
        <li>
          <h3 className="token-steps__title">Create a token on GitHub</h3>
          <p className="field__hint">
            Choose a fine-grained token, only the repositories agents may touch, and these
            permissions:
          </p>
          <dl className="token-rights">
            {PERMISSIONS.map(([name, level, use]) => (
              <div key={name}>
                <dt dir="auto">{name}</dt>
                <dd>
                  {level}
                  <span className="token-rights__use"> – {use}</span>
                </dd>
              </div>
            ))}
          </dl>
          <a className="btn" href={`${url}${TOKEN_PATH}`} target="_blank" rel="noopener noreferrer">
            <ExternalLink size={14} aria-hidden /> Create a token
          </a>
        </li>
        <li>
          <h3 className="token-steps__title">
            <label htmlFor={`${id}-token`}>Personal access token</label>
          </h3>
          <div className="field">
            <PasswordInput
              id={`${id}-token`}
              className="input mono"
              autoComplete="off"
              spellCheck={false}
              autoFocus={isReplacing}
              value={token}
              aria-invalid={Boolean(error)}
              aria-describedby={`${error ? `${id}-token-error ` : ""}${id}-token-hint`}
              onChange={(event) => {
                setToken(event.target.value);
                setError(null);
              }}
            />
            {error && (
              <span dir="auto" className="field__error" id={`${id}-token-error`} role="alert">
                {error}
              </span>
            )}
            <span className="field__hint" id={`${id}-token-hint`}>
              Stored on this machine only and never shown to models.
            </span>
          </div>
          <div className="form-actions">
            <button
              type="submit"
              className="btn btn--primary"
              disabled={isSaving}
              aria-busy={isSaving}
            >
              {isSaving ? "Checking…" : isReplacing ? "Save new token" : "Connect GitHub"}
            </button>
            {isReplacing && (
              <button type="button" className="btn btn--ghost" onClick={onCancel}>
                Cancel
              </button>
            )}
          </div>
        </li>
      </ol>
    </form>
  );
}
