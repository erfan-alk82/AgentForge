import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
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

describe("NewTaskView", () => {
  afterEach(() => vi.restoreAllMocks());

  it("asks to connect a provider when none exist", () => {
    render(<NewTaskView providers={resource([])} workspaces={workspaceResource([])} onCreated={vi.fn()} />);

    const link = screen.getByRole("link", { name: /connect a provider/i });
    expect(link).toHaveAttribute("href", "#/providers");
  });

  it("validates an empty task without calling the API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    render(<NewTaskView providers={resource([provider])} workspaces={workspaceResource([workspace])} onCreated={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /start/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(/describe the task/i);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("creates a run with the selected provider and opens it", async () => {
    const run = { id: "r1", status: "running" };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(run), { status: 201, headers: { "Content-Type": "application/json" } }),
    );
    const onCreated = vi.fn();
    render(<NewTaskView providers={resource([provider])} workspaces={workspaceResource([workspace])} onCreated={onCreated} />);

    await userEvent.type(screen.getByLabelText("Task"), "List files");
    await userEvent.click(screen.getByRole("button", { name: /start/i }));

    const body = JSON.parse(fetchMock.mock.calls[0][1]?.body as string);
    expect(body).toEqual({ task: "List files", provider_id: "p1", mode: "single", workspace_id: "w1" });
    expect(onCreated).toHaveBeenCalledWith(run);
    expect(window.location.hash).toBe("#/runs/r1");
  });
});
