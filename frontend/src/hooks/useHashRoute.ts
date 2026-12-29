import { useEffect, useState } from "react";

export type Route =
  | { name: "new" }
  | { name: "providers" }
  | { name: "workspaces" }
  | { name: "agents" }
  | { name: "monitoring" }
  | { name: "integrations"; repo?: string }
  | { name: "skills" }
  | { name: "memory" }
  | { name: "settings" }
  | { name: "approvals" }
  | { name: "specs" }
  | { name: "issues" }
  | { name: "chat"; chatId: string | null }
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
  const repoMatch = /^\/integrations\/([\w.-]+\/[\w.-]+)$/.exec(path);
  if (repoMatch) return { name: "integrations", repo: repoMatch[1] };
  if (path === "/skills") return { name: "skills" };
  if (path === "/memory") return { name: "memory" };
  if (path === "/settings") return { name: "settings" };
  if (path === "/approvals") return { name: "approvals" };
  if (path === "/specs") return { name: "specs" };
  if (path === "/issues") return { name: "issues" };
  if (path === "/chat") return { name: "chat", chatId: null };
  const chatMatch = /^\/chat\/([\w-]+)$/.exec(path);
  if (chatMatch) return { name: "chat", chatId: chatMatch[1] };
  return { name: "new" };
}

export const routeHref = {
  newTask: "#/",
  providers: "#/providers",
  workspaces: "#/workspaces",
  agents: "#/agents",
  monitoring: "#/monitoring",
  integrations: "#/integrations",
  repository: (repo: string) => `#/integrations/${repo}`,
  skills: "#/skills",
  memory: "#/memory",
  settings: "#/settings",
  approvals: "#/approvals",
  specs: "#/specs",
  issues: "#/issues",
  chat: (id?: string) => (id ? `#/chat/${id}` : "#/chat"),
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
