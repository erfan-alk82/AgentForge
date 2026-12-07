import { useEffect, useState } from "react";

export type Route =
  | { name: "new" }
  | { name: "providers" }
  | { name: "workspaces" }
  | { name: "agents" }
  | { name: "monitoring" }
  | { name: "integrations" }
  | { name: "skills" }
  | { name: "run"; runId: string };

export function parseHash(hash: string): Route {
  const path = hash.replace(/^#/, "");
  const runMatch = /^\/runs\/([\w-]+)$/.exec(path);
  if (runMatch) return { name: "run", runId: runMatch[1] };
  if (path === "/providers") return { name: "providers" };
  if (path === "/workspaces") return { name: "workspaces" };
  if (path === "/agents") return { name: "agents" };
  if (path === "/monitoring") return { name: "monitoring" };
  if (path === "/integrations") return { name: "integrations" };
  if (path === "/skills") return { name: "skills" };
  return { name: "new" };
}

export const routeHref = {
  newTask: "#/",
  providers: "#/providers",
  workspaces: "#/workspaces",
  agents: "#/agents",
  monitoring: "#/monitoring",
  integrations: "#/integrations",
  skills: "#/skills",
  run: (id: string) => `#/runs/${id}`,
};

export function navigate(href: string): void {
  window.location.hash = href;
}

/** Hash routing keeps the static build servable from any local web server. */
export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
