import { useEffect } from "react";
import { api, errorMessage } from "../api/client";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { toast } from "../lib/toast";

/** GitHub sends the person back here with a one-time code after creating the app. */
export function GitHubAppReturn() {
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const code = query.get("code");
    const state = query.get("state");
    if (!query.has("github_app") || !code || !state) return;
    // Taken out of the address at once, so a reload does not send it again.
    window.history.replaceState(null, "", window.location.pathname + window.location.hash);
    api
      .completeApp(code, state)
      .then(() => {
        toast("GitHub App created");
        navigate(routeHref.integrations);
      })
      .catch((err: unknown) => toast(errorMessage(err)));
  }, []);
  return null;
}
