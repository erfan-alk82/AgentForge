import { LogOut } from "lucide-react";
import { api, LOGIN_REQUIRED_EVENT } from "../api/client";
import { useResource } from "../hooks/useResource";

/** Who is signed in, and a way out. Nothing to show in local mode. */
export function AccountPanel() {
  const me = useResource(api.me);
  if (me.data?.mode !== "users") return null;

  const signOut = async () => {
    try {
      await api.logout();
    } finally {
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    }
  };

  return (
    <section className="split" aria-labelledby="account-title">
      <div className="split__intro">
        <h2 className="panel__title" id="account-title">
          Account
        </h2>
        <p className="field__hint">
          Signed in as {me.data.name}
          {me.data.is_admin ? " (administrator)" : ""}.
        </p>
      </div>
      <div className="split__body panel">
        <button type="button" className="btn" onClick={() => void signOut()}>
          <LogOut size={14} aria-hidden /> Sign out
        </button>
      </div>
    </section>
  );
}
