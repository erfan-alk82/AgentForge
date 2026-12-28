import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Provider } from "../api/types";
import type { Resource } from "../hooks/useResource";
import { AgentsView } from "./AgentsView";

const providers = { data: [], error: null, loading: false, reload: vi.fn() } as unknown as Resource<
  Provider[]
>;

describe("AgentsView", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    vi.spyOn(api, "listTools").mockResolvedValue([]);
    vi.spyOn(api, "listSkills").mockResolvedValue([]);
    vi.spyOn(api, "agentTemplates").mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it("does not claim there is nothing when loading fails", async () => {
    vi.spyOn(api, "listAgents").mockRejectedValue(new Error("Backend is down"));
    vi.spyOn(api, "listWorkflows").mockRejectedValue(new Error("Backend is down"));
    render(<AgentsView providers={providers} />);

    expect(await screen.findByText(/Backend is down/)).toBeInTheDocument();
    expect(screen.queryByText("No workflows yet")).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Workflows" })).toBeInTheDocument();
  });

  it("says so when there are no workflows and no agents", async () => {
    vi.spyOn(api, "listAgents").mockResolvedValue([]);
    vi.spyOn(api, "listWorkflows").mockResolvedValue([]);
    render(<AgentsView providers={providers} />);

    expect(await screen.findByText("No workflows yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /^Agents/ }));
    await waitFor(() => expect(screen.getByText("No agents yet")).toBeInTheDocument());
  });
});
