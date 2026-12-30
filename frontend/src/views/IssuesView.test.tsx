import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Provider } from "../api/types";
import { takeDraft } from "../lib/draft";
import { parseIssueRef } from "../lib/issues";
import { forget } from "../lib/persist";
import { IssuesView } from "./IssuesView";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

const ISSUE = {
  repo: "octo/app",
  number: 3,
  title: "Delete button is missing",
  state: "open",
  url: "https://github.com/octo/app/issues/3",
  author: "mallory",
  labels: ["bug"],
  assignees: ["someone"],
  milestone: null,
  comments: 0,
  updated_at: "2026-12-01T00:00:00Z",
};

afterEach(() => {
  vi.restoreAllMocks();
  // The page remembers its repository and filters.
  ["issues.repo", "issues.state", "issues.filters"].forEach(forget);
});

describe("issues", () => {
  it("reads an address or a short reference", () => {
    const wanted = { repo: "o/a", number: 12 };
    expect(parseIssueRef("https://github.com/o/a/issues/12#issuecomment-1")).toEqual(wanted);
    expect(parseIssueRef(" o/a#12 ")).toEqual(wanted);
    expect(parseIssueRef("https://github.com/o/a/pull/12")).toBeNull();
  });

  it("goes from an issue to a task without typing its text", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/github/repos")) {
        return json({ defaults: {}, repos: [{ repo: "octo/app", settings: {} }] });
      }
      if (url.endsWith("/work")) {
        return json({ suggestion: "quick", reason: "", tasks: [], runs: [], specs: [] });
      }
      if (url.includes("/issues/3")) {
        const detail = { body: "Text", discussion: [], pulls: [], assigned_to_other: true };
        return json({ ...ISSUE, ...detail, private: true });
      }
      return json({ issues: [ISSUE], page: 1, has_more: false });
    });
    render(<IssuesView />);

    await userEvent.click(await screen.findByRole("button", { name: /Delete button/ }));
    expect(await screen.findByText("Assigned to someone.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Work on this issue/ }));

    expect(takeDraft()?.issues).toEqual([{ repo: "octo/app", number: 3 }]);
  });

  it("never shows the issues of the repository you left", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/github/repos")) {
        const repos = ["octo/app", "octo/docs"].map((repo) => ({ repo, settings: {} }));
        return json({ defaults: {}, repos });
      }
      if (decodeURIComponent(url).includes("octo/docs")) throw new TypeError("Down");
      return json({ issues: [ISSUE], page: 1, has_more: false });
    });
    render(<IssuesView />);
    await screen.findByRole("button", { name: /Delete button/ });

    await userEvent.click(screen.getByRole("combobox", { name: "Repository" }));
    await userEvent.click(await screen.findByRole("option", { name: "octo/docs" }));

    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Delete button/ })).toBeNull();
  });

  it("clears the filters from an empty result", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/github/repos")) {
        return json({ defaults: {}, repos: [{ repo: "octo/app", settings: {} }] });
      }
      return json({ issues: url.includes("zzz") ? [] : [ISSUE], page: 1, has_more: false });
    });
    render(<IssuesView />);

    await userEvent.type(await screen.findByLabelText("Search"), "zzz{Enter}");
    await screen.findByText("No issues match");
    await userEvent.click(screen.getAllByRole("button", { name: "Clear filters" }).at(-1)!);

    expect(await screen.findByRole("button", { name: /Delete button/ })).toBeTruthy();
    expect(screen.getByLabelText("Search")).toHaveValue("");
  });

  it("adds the chosen issues to the task board", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/github/repos")) {
        return json({ defaults: {}, repos: [{ repo: "octo/app", settings: {} }] });
      }
      if (url.endsWith("/issues/board")) return json([{ id: "t", title: "x", status: "todo" }]);
      return json({ issues: [ISSUE], page: 1, has_more: false });
    });
    render(<IssuesView providers={[{ id: "p", name: "Local" } as Provider]} />);

    await userEvent.click(await screen.findByRole("checkbox", { name: "Choose #3" }));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to the task board" }));

    const sent = calls.mock.calls.find(([url]) => String(url).endsWith("/issues/board"));
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({ numbers: [3], provider_id: "p" });
  });
});
