import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type MockInstance } from "vitest";
import type { Provider, Workspace } from "../api/types";
import type { Resource } from "../hooks/useResource";
import { NewTaskView } from "./NewTaskView";

const provider: Provider = {
  id: "p1",
  name: "Local",
  kind: "openai_compatible",
  base_url: "http://localhost:11434/v1",
  model: "qwen",
  has_api_key: false,
  api_key_hint: null,
  created_at: "2026-12-05T10:00:00+00:00",
  overrides: { context_window: null, max_output_tokens: null, tool_calling: null, vision: null, streaming: null, input_price: null, output_price: null },
  fallback_provider_id: null,
  limits: {
    requests_per_minute: null,
    tokens_per_day: null,
    cost_per_day: null,
    tokens_per_run: null,
    cost_per_run: null,
  },
  capabilities: {
    context_window: null, max_output_tokens: null, tool_calling: null, vision: null, streaming: null,
    input_price: 0, output_price: 0, local: true, preset: "ollama", known_model: null,
    sources: {}, prices_as_of: null, pricing_url: null, note: null, warnings: [],
  },
};

const workspace: Workspace = {
  id: "w1",
  name: "Default",
  path: "/ws",
  is_default: true,
  created_at: "2026-12-05T10:00:00+00:00",
  last_used_at: null,
};

const workspaceResource = (data: Workspace[]): Resource<Workspace[]> => ({
  data,
  error: null,
  loading: false,
  reload: vi.fn(),
});

const resource = (data: Provider[]): Resource<Provider[]> => ({
  data,
  error: null,
  loading: false,
  reload: vi.fn(),
});

type FetchMock = MockInstance<typeof fetch>;

const LISTS = ["/api/v1/agents", "/api/v1/workflows", "/api/v1/skills", "/api/v1/workers"];

/** Agent, workflow and skill lists are empty; POST /api/v1/runs returns `run`. */
function mockApi(run: unknown): FetchMock {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const body = LISTS.some((path) => url.endsWith(path))
      ? []
      : url.endsWith("/api/v1/settings/permissions")
        ? { files: "ask", commands: "ask", github: "ask" }
        : run;
    return new Response(JSON.stringify(body), {
      status: 201,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function runRequests(fetchMock: FetchMock) {
  return fetchMock.mock.calls.filter(([url]) => String(url) === "/api/v1/runs");
}

describe("NewTaskView", () => {
  afterEach(() => vi.restoreAllMocks());

  it("asks to connect a provider when none exist", () => {
    render(<NewTaskView providers={resource([])} workspaces={workspaceResource([])} runs={[]} onCreated={vi.fn()} />);

    const link = screen.getByRole("link", { name: /connect a provider/i });
    expect(link).toHaveAttribute("href", "#/providers");
  });

  it("validates an empty task without calling the API", async () => {
    const fetchMock = mockApi({ id: "r1" });
    render(<NewTaskView providers={resource([provider])} workspaces={workspaceResource([workspace])} runs={[]} onCreated={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /start/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(/describe the task/i);
    expect(runRequests(fetchMock)).toHaveLength(0);
  });

  it("creates a run with the selected provider and opens it", async () => {
    const run = { id: "r1", status: "running" };
    const fetchMock = mockApi(run);
    const onCreated = vi.fn();
    render(<NewTaskView providers={resource([provider])} workspaces={workspaceResource([workspace])} runs={[]} onCreated={onCreated} />);

    await userEvent.type(screen.getByLabelText("Task"), "List files");
    await userEvent.click(screen.getByRole("button", { name: /start/i }));

    const [request] = runRequests(fetchMock);
    const body = JSON.parse(request[1]?.body as string);
    expect(body).toEqual({
      task: "List files",
      provider_id: "p1",
      mode: "single",
      workspace_id: "w1",
      agent_id: null,
      workflow_id: null,
      skills: [],
      context_run_ids: [],
      files: [],
      uploads: [],
      permissions: null,
    });
    expect(onCreated).toHaveBeenCalledWith(run);
    expect(window.location.hash).toBe("#/runs/r1");
  });
});
