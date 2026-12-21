import { useEffect, useState } from "react";
import { LogIn, Key, ShieldAlert } from "lucide-react";
import { api, errorMessage, loadAuthToken, setAuthToken } from "../api/client";
import { routeHref, navigate } from "../hooks/useHashRoute";

/** Sign-in page. In local mode the backend issues a per-launch token that the UI
 *  retrieves automatically, so the user never has to copy it by hand. */
export function SignInView() {
  const [status, setStatus] = useState<"checking" | "signing" | "signed">("checking");
  const [error, setError] = useState<string | null>(null);
  const [manualToken, setManualToken] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function initialize() {
      // Restore any previously persisted token.
      const restored = loadAuthToken();
      if (restored) {
        setStatus("signed");
        navigate(routeHref.newTask);
        return;
      }
      setStatus("checking");
      try {
        const result = await api.auth.status();
        if (result.token_required && result.mode === "local") {
          // Local mode: sign in automatically with the per-launch token.
          setStatus("signing");
          const logged = await api.auth.login();
          if (!cancelled && logged.token) {
            setAuthToken(logged.token);
            setStatus("signed");
            navigate(routeHref.newTask);
          } else if (!cancelled) {
            setError("The backend did not issue a sign-in token.");
            setStatus("checking");
          }
        } else if (result.token_required) {
          // Server mode: the user must provide a bearer token.
          if (!cancelled) setStatus("checking");
        } else {
          // No auth configured: go straight to the app.
          if (!cancelled) {
            setStatus("signed");
            navigate(routeHref.newTask);
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(errorMessage(err));
          setStatus("checking");
        }
      }
    }

    initialize();
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = async () => {
    setError(null);
    setStatus("signing");
    try {
      const logged = await api.auth.login();
      if (logged.token) {
        setAuthToken(logged.token);
        setStatus("signed");
        navigate(routeHref.newTask);
      } else {
        setAuthToken(manualToken || null);
        setStatus("signed");
        navigate(routeHref.newTask);
      }
    } catch (err) {
      setError(errorMessage(err));
      setStatus("checking");
    }
  };

  return (
    <div className="page signin">
      <div className="signin__card">
        <div className="signin__header">
          <Key size={28} aria-hidden className="signin__icon" />
          <h1 className="signin__title">Sign in to AgentForge</h1>
        </div>
        {status === "checking" && (
          <p className="signin__lede">Checking authentication…</p>
        )}
        {status === "signing" && (
          <p className="signin__lede">Signing in…</p>
        )}
        {status === "signed" && (
          <p className="signin__lede">Signed in. Opening AgentForge…</p>
        )}
        {error && (
          <div className="signin__error" role="alert">
            <ShieldAlert size={16} aria-hidden />
            {error}
          </div>
        )}
        {status === "checking" && (
          <form className="signin__form" onSubmit={(e) => {
            e.preventDefault();
            void signIn();
          }}>
            <label className="field__label">Bearer token</label>
            <input
              className="input"
              type="text"
              placeholder="Paste the bearer token shown in the backend console"
              value={manualToken}
              onChange={(e) => setManualToken(e.target.value)}
              autoComplete="off"
            />
            <p className="field__hint">
              In local mode AgentForge issues a per-launch token automatically.
              In server mode use the bearer token configured with
              <code>AGENTFORGE_AUTH_TOKEN</code>.
            </p>
            <button className="button button__primary" type="submit">
              <LogIn size={16} aria-hidden /> Sign in
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
