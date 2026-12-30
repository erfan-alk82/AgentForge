import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FinishTask } from "./FinishTask";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

const PLAN = {
  repo: "o/a",
  head: "agentforge/x",
  base: "main",
  message: "Fix it",
  files: ["app.py"],
  commits: [],
  file_count: 3,
  commit_count: null,
  title: "Fix it",
  body: "Closes #3",
  draft: false,
  labels: [],
  reviewers: [],
  assignees: [],
  comment: "",
  note: "",
  push: true,
  open_pull: true,
  digest: "d".repeat(64),
};

afterEach(() => vi.restoreAllMocks());

describe("finishing a task", () => {
  it("sends only what was previewed", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/preview")) return json(PLAN);
      if (init?.method === "POST") {
        return json({ branch: PLAN.head, committed: true, pushed: true, url: "https://x.test/1" });
      }
      return json(null);
    });
    render(<FinishTask runId="r1" />);

    await userEvent.click(await screen.findByRole("button", { name: /Commit and open/ }));
    await userEvent.click(screen.getByRole("button", { name: "Show preview" }));
    expect(await screen.findByText("Closes #3")).toBeTruthy();
    expect(screen.getByText(/2 more files are not listed/)).toBeTruthy();
    expect(screen.getByText(/origin\/main can't be read/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Commit, push and open pull request" }));

    const sent = fetchMock.mock.calls
      .map(([, init]) => String(init?.body ?? ""))
      .find((body) => body.includes("digest"));
    expect(JSON.parse(sent ?? "{}").digest).toBe(PLAN.digest);
    expect(await screen.findByRole("link", { name: /View pull request/ })).toBeTruthy();
  });

  it("offers no second commit while the state is unknown", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new Error("Down"))
      .mockImplementation(async () => json({ branch: "b", committed: true, pushed: true, url: "https://x.test/1" }));
    render(<FinishTask runId="r2" />);

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("link", { name: /View pull request/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Commit and open/ })).toBeNull();
  });
});
