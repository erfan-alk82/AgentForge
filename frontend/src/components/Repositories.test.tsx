import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { ConnectedRepo, Repositories as Stored } from "../api/types";
import { forget } from "../lib/persist";
import { Repositories } from "./Repositories";
import { RepositoryPage } from "./RepositoryPage";

const REPO: ConnectedRepo = {
  repo: "octo/app",
  workspace: null,
  default_branch: "main",
  rights: {
    private: true,
    read_code: true,
    push: false,
    read_issues: true,
    read_pulls: true,
    read_checks: false,
  },
  health: null,
  settings: {},
};
const STORED: Stored = { defaults: { pr_draft: true }, repos: [REPO] };

const resource = (data: Stored) => ({
  data,
  error: null,
  loading: false,
  reload: vi.fn().mockResolvedValue(undefined),
});

beforeEach(() => {
  forget("repo-settings.octo/app");
  vi.spyOn(api, "listRepositories").mockResolvedValue(STORED);
  vi.spyOn(api, "listAgents").mockResolvedValue([]);
  vi.spyOn(api, "listWorkflows").mockResolvedValue([]);
  vi.spyOn(api, "listWorkspaces").mockResolvedValue([]);
  vi.spyOn(api, "githubStatus").mockResolvedValue({
    connected: true,
    login: "sam-example",
    token_hint: "…1234",
    url: "https://github.com",
  });
  vi.spyOn(api, "labelRule").mockResolvedValue({
    enabled: false,
    label: "agent",
    provider_id: "",
    per_day: 5,
    started_today: 0,
    last: "",
  });
});
afterEach(() => vi.restoreAllMocks());

describe("connected repositories", () => {
  it("links each repository to its page and says what the token lacks", () => {
    render(<Repositories stored={resource(STORED)} />);

    const link = screen.getByRole("link", { name: /octo\/app/ });
    expect(link).toHaveAttribute("href", "#/integrations/octo/app");
    expect(screen.getByText("Rights missing")).toBeInTheDocument();
    expect(screen.getByText("The token lacks: push branches, checks.")).toBeInTheDocument();
  });

  it("connects a repository picked from the list, with the folder that is its clone", async () => {
    vi.spyOn(api, "availableRepositories").mockResolvedValue([
      { repo: "octo/app", private: true },
      { repo: "octo/docs", private: false },
    ]);
    vi.spyOn(api, "listWorkspaces").mockResolvedValue([
      { id: "w1", name: "docs", path: "/work/docs", is_default: true, created_at: "", last_used_at: null },
    ]);
    vi.spyOn(api, "suggestedWorkspace").mockResolvedValue("/work/docs");
    const connect = vi.spyOn(api, "connectRepository").mockResolvedValue(STORED);
    render(<Repositories stored={resource(STORED)} />);

    await userEvent.click(screen.getByRole("button", { name: "Connect repository" }));
    const options = await screen.findByRole("list", { name: /your account can reach/ });
    expect(within(options).queryByText("octo/app")).toBeNull();
    await userEvent.click(within(options).getByRole("button", { name: "octo/docs" }));
    expect(await screen.findByText(/already a clone of it/)).toBeInTheDocument();
    const submit = screen.getAllByRole("button", { name: "Connect repository" }).at(-1);
    await userEvent.click(submit!);

    expect(connect).toHaveBeenCalledWith("octo/docs", "/work/docs");
  });

  it("refuses a repository that is connected already, at the field", async () => {
    vi.spyOn(api, "availableRepositories").mockResolvedValue([]);
    vi.spyOn(api, "suggestedWorkspace").mockResolvedValue(null);
    const connect = vi.spyOn(api, "connectRepository");
    render(<Repositories stored={resource(STORED)} />);

    await userEvent.click(screen.getByRole("button", { name: "Connect repository" }));
    await userEvent.type(screen.getByLabelText("Repository"), "https://github.com/Octo/App{Enter}");

    expect(await screen.findByText("Octo/App is connected already.")).toBeInTheDocument();
    expect(connect).not.toHaveBeenCalled();
  });
});

describe("one repository's page", () => {
  it("shows what an empty field falls back to and saves only what was filled in", async () => {
    const update = vi.spyOn(api, "updateRepository").mockResolvedValue(STORED);
    render(<RepositoryPage repo="octo/app" />);

    const base = await screen.findByLabelText("Base branch");
    expect(base).toHaveAttribute("placeholder", "Default: main");
    expect(screen.getByRole("combobox", { name: "Open as" })).toHaveTextContent("Default: Draft");
    expect(screen.getByRole("button", { name: "Save settings" })).toBeDisabled();

    await userEvent.type(base, "develop");
    await userEvent.type(screen.getByLabelText("Test command"), "npm test");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(update).toHaveBeenCalledWith(
      "octo/app",
      null,
      expect.objectContaining({
        base_branch: "develop",
        test_command: "npm test",
        pr_draft: null,
        labels: null,
        agent_id: null,
        actions: {},
      }),
    );
  });

  it("does not send a branch pattern the server would refuse", async () => {
    const update = vi.spyOn(api, "updateRepository");
    render(<RepositoryPage repo="octo/app" />);

    const pattern = await screen.findByLabelText("Branch name pattern");
    await userEvent.type(pattern, "agents/work");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(await screen.findByText(/contains \{id\}/)).toBeInTheDocument();
    expect(pattern).toHaveAttribute("aria-invalid", "true");
    expect(update).not.toHaveBeenCalled();
  });

  it("keeps unsaved edits when the person leaves and comes back", async () => {
    const page = render(<RepositoryPage repo="octo/app" />);
    await userEvent.type(await screen.findByLabelText("Base branch"), "develop");
    page.unmount();

    render(<RepositoryPage repo="octo/app" />);
    expect(await screen.findByLabelText("Base branch")).toHaveValue("develop");
    await userEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    expect(screen.getByLabelText("Base branch")).toHaveValue("");
  });

  it("says what a missing right stops", async () => {
    render(<RepositoryPage repo="octo/app" />);
    expect(await screen.findByText(/finished work can’t be pushed/)).toBeInTheDocument();
  });
});
