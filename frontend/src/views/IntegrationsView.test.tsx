import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { GitHubStatus } from "../api/types";
import { IntegrationsView } from "./IntegrationsView";

const CONNECTED: GitHubStatus = {
  connected: true,
  login: "sam-example",
  token_hint: "…1234",
  url: "https://github.com",
};

beforeEach(() => {
  vi.spyOn(api, "listRepositories").mockResolvedValue({ defaults: {}, repos: [] });
  vi.spyOn(api, "listTools").mockResolvedValue([]);
  vi.spyOn(api, "listMcpServers").mockResolvedValue([]);
  vi.spyOn(api, "projectmemPreset").mockResolvedValue({ available: true });
});
afterEach(() => vi.restoreAllMocks());

describe("IntegrationsView", () => {
  it("says when the connection could not be read, instead of showing nothing", async () => {
    const status = vi.spyOn(api, "githubStatus").mockRejectedValueOnce(new Error("Out of order"));
    render(<IntegrationsView />);

    expect(await screen.findByText("Out of order")).toBeInTheDocument();
    status.mockResolvedValue(CONNECTED);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Connected as sam-example/)).toBeInTheDocument();
  });

  it("shows a refused token at its field and keeps it there", async () => {
    vi.spyOn(api, "githubStatus").mockResolvedValue({ ...CONNECTED, connected: false });
    vi.spyOn(api, "githubConnect").mockRejectedValue(new Error("Bad credentials"));
    render(<IntegrationsView />);

    const field = await screen.findByLabelText("Personal access token");
    await userEvent.type(field, "not-a-real-token");
    await userEvent.click(screen.getByRole("button", { name: "Connect GitHub" }));

    expect(await screen.findByText("Bad credentials")).toBeInTheDocument();
    expect(field).toHaveValue("not-a-real-token");
    expect(field).toHaveAttribute("aria-invalid", "true");
  });

  it("replaces a token without disconnecting first", async () => {
    vi.spyOn(api, "githubStatus").mockResolvedValue(CONNECTED);
    const connect = vi.spyOn(api, "githubConnect").mockResolvedValue(CONNECTED);
    render(<IntegrationsView />);

    await userEvent.click(await screen.findByRole("button", { name: "Replace token" }));
    await userEvent.type(screen.getByLabelText("Personal access token"), "another-example");
    await userEvent.click(screen.getByRole("button", { name: "Save new token" }));

    expect(connect).toHaveBeenCalledWith("another-example");
    expect(await screen.findByText(/Connected as sam-example/)).toBeInTheDocument();
  });
});
