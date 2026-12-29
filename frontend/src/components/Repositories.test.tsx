import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Repositories } from "./Repositories";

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
  it("says the rights in words and saves only what was filled in", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => json(STORED));
    render(<Repositories />);

    expect(await screen.findByText(/Missing permission: push, checks\./)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Settings" }));
    await userEvent.type(screen.getByLabelText("Base branch"), "develop");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(String(put?.[0])).toBe("/api/v1/settings/github/repos/octo/app");
    const sent = JSON.parse(String(put?.[1]?.body));
    expect(sent.settings).toMatchObject({ base_branch: "develop", labels: null, actions: {} });
  });
});
