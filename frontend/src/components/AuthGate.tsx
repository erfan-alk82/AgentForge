import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, errorMessage, LOGIN_REQUIRED_EVENT } from "../api/client";
import { LoadingState } from "./States";

type Gate = "checking" | "signed-out" | "ready";

/**
 * Shows the sign-in form when the server asks for one (users mode). In local mode the UI's
 * server signs every request, so this renders the app straight away.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [gate, setGate] = useState<Gate>("checking");

  const check = useCallback(async () => {
    try {
      await api.me();
      setGate("ready");
    } catch (error) {
      // Anything else (the backend is down) is the app's own connection state to show.
      setGate(error instanceof ApiError && error.code === "login_required" ? "signed-out" : "ready");
    }
  }, []);

  useEffect(() => {
    void check();
    const signOut = () => setGate("signed-out");
    window.addEventListener(LOGIN_REQUIRED_EVENT, signOut);
    return () => window.removeEventListener(LOGIN_REQUIRED_EVENT, signOut);
  }, [check]);

  if (gate === "checking") return <LoadingState label="Connecting…" />;
  if (gate === "signed-out") return <SignIn onSignedIn={() => setGate("ready")} />;
  return <>{children}</>;
}

function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(name, password);
      onSignedIn();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <main className="page page--narrow">
      <header className="page__header">
        <div>
          <h1 className="page__title">Sign in to AgentForge</h1>
          <p className="page__lede">Ask your server's administrator for an account.</p>
        </div>
      </header>
      <form className="panel stack" onSubmit={(event) => void submit(event)}>
        <label className="field">
          <span className="field__label">Name</span>
          <input dir="auto"
            className="input"
            autoComplete="username"
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
            autoFocus
          />
        </label>
        <label className="field">
          <span className="field__label">Password</span>
          <input
            className="input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </div>
      </form>
    </main>
  );
}
