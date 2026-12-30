import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Repositories } from "./Repositories";
import { RepositoryPage } from "./RepositoryPage";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

const STORED = {
  defaults: {},
  repos: [
    {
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
    },
  ],
};

afterEach(() => vi.restoreAllMocks());

describe("connected repositories", () => {
  const answers = () =>
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      return json(/agents|workflows|workspaces/.test(url) ? [] : STORED);
    });

  it("lists each repository with a link to its own page", async () => {
    answers();
    render(<Repositories />);

    const link = await screen.findByRole("link", { name: /octo\/app/ });
    expect(link.getAttribute("href")).toBe("#/integrations/octo/app");
    expect(screen.getByText(/Missing permission: push, checks\./)).toBeTruthy();
  });

  it("saves only what was filled in on the repository's page", async () => {
    const fetchMock = answers();
    render(<RepositoryPage repo="octo/app" />);

    await userEvent.type(await screen.findByLabelText("Base branch"), "develop");
    await userEvent.type(screen.getByLabelText("Test command"), "npm test");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(String(put?.[0])).toBe("/api/v1/settings/github/repos/octo/app");
    const sent = JSON.parse(String(put?.[1]?.body));
    expect(sent.settings).toMatchObject({
      base_branch: "develop",
      test_command: "npm test",
      labels: null,
      agent_id: null,
      actions: {},
    });
  });
});
