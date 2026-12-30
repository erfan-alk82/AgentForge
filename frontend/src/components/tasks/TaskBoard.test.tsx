import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api/client";
import { useResource } from "../../hooks/useResource";
import { TaskBoard } from "./TaskBoard";

const load = () => api.listTasks();

function Board() {
  const tasks = useResource(load);
  return (
    <TaskBoard
      tasks={tasks}
      specs={[]}
      specId=""
      onSpecChange={vi.fn()}
      onOpenSpecs={vi.fn()}
    />
  );
}

const held = {
  id: "t1",
  spec_id: "s1",
  title: "Reset page",
  detail: "",
  status: "todo",
  depends_on: [],
  run_id: null,
  claimed_by: "sara",
  ready: false,
};

const mockTasks = () =>
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const body = String(input).endsWith("/release") ? held : [held];
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });

describe("TaskBoard", () => {
  afterEach(() => vi.restoreAllMocks());

  it("releases a held task only after the user confirms", async () => {
    const fetchMock = mockTasks();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const released = () =>
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/tasks/t1/release"));
    render(<Board />);
    const button = await screen.findByRole("button", { name: "Release Reset page" });

    await userEvent.click(button);
    expect(released()).toHaveLength(0);

    confirm.mockReturnValue(true);
    await userEvent.click(button);
    expect(released()).toHaveLength(1);
  });

  it("shows where the checks of a pull request stand", async () => {
    const ci = {
      url: "https://github.com/octo/app/pull/7",
      status: "handed_over",
      outcome: "failed",
      checks: [{ name: "backend", outcome: "failed", url: "https://github.com/octo/app/runs/5" }],
      detail: "CI still fails after 2 fix attempts: backend.",
      attempts: 2,
      fix_run_id: null,
    };
    const done = { ...held, status: "done", claimed_by: null, pr_url: ci.url, ci };
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify([done]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    render(<Board />);

    expect(await screen.findByText("Checks need you")).toBeInTheDocument();
    expect(screen.getByText(ci.detail)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "backend" })).toBeInTheDocument();
  });

  it("sends a pull request only after showing exactly what it says", async () => {
    const done = { ...held, status: "done", claimed_by: null };
    const preview = {
      repo: "octo/app",
      head: "agentforge/reset-t1",
      base: "main",
      title: "Reset page",
      body: "## At a glance",
      digest: "d".repeat(64),
      number: null,
      url: null,
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      const body = url.endsWith("/preview")
        ? preview
        : url.endsWith("/pull-request")
          ? { number: 7, url: "https://github.com/octo/app/pull/7", updated: false }
          : [done];
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const sent = () =>
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/tasks/t1/pull-request"));
    render(<Board />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Pull request for Reset page" }),
    );
    expect(await screen.findByText("## At a glance")).toBeInTheDocument();
    expect(sent()).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Open pull request" }));
    expect(sent()).toHaveLength(1);
    expect(JSON.parse(String(sent()[0][1]?.body)).digest).toBe(preview.digest);
  });
});

describe("TaskBoard working copies", () => {
  afterEach(() => vi.restoreAllMocks());

  it("deletes work that exists nowhere else only after a second confirmation", async () => {
    const task = {
      ...held,
      status: "done",
      claimed_by: null,
      branch: "agentforge/reset-t1",
      worktree: "/data/worktrees/reset-t1",
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      const refused = url.endsWith("force=false");
      const body = refused
        ? { error: { code: "worktree_unpushed", message: "It has unpushed commits." } }
        : url.includes("/worktree?")
          ? task
          : [task];
      return new Response(JSON.stringify(body), {
        status: refused ? 409 : 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const forced = () =>
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("force=true"));
    const confirm = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(true)
      .mockReturnValueOnce(false);
    render(<Board />);
    const button = await screen.findByRole("button", {
      name: "Remove the working copy of Reset page",
    });

    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("It has unpushed commits.");
    expect(forced()).toHaveLength(0);

    confirm.mockReturnValue(true);
    await userEvent.click(button);
    await vi.waitFor(() => expect(forced()).toHaveLength(1));
  });
});
