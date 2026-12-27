import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { MemoryItem, RunEvent, Workspace } from "../api/types";
import { ApprovalGate } from "../components/ApprovalGate";
import { draftProblems, EMPTY_DRAFT, toInput } from "../components/MemoryForm";
import type { Resource } from "../hooks/useResource";
import { parsePaths, pathProblem, sourceLabel } from "../lib/memory";
import { buildTimeline } from "../lib/timeline";
import { MemoryView } from "./MemoryView";

const WS = {
  id: "w1",
  name: "Shop",
  path: "/home/me/shop",
  is_default: true,
  created_at: "2026-12-01T10:00:00+00:00",
  last_used_at: null,
} as unknown as Workspace;

const workspaces: Resource<Workspace[]> = {
  data: [WS],
  error: null,
  loading: false,
  reload: async () => {},
};

function item(overrides: Partial<MemoryItem>): MemoryItem {
  return {
    id: "m1",
    workspace: WS.path,
    kind: "decision",
    title: "Auth uses JWT",
    body: "Mobile clients can't keep cookies.",
    paths: ["src/auth/"],
    source: { type: "user", run_id: null, agent: null, ref: null },
    confidence: 1,
    status: "active",
    created_at: "2026-12-01T10:00:00+00:00",
    updated_at: "2026-12-01T10:00:00+00:00",
    ...overrides,
  };
}

const PROPOSAL = item({
  id: "m2",
  kind: "fact",
  title: "Tests need Redis",
  status: "proposed",
  confidence: 0.3,
  source: { type: "agent", run_id: "r1", agent: "Coder", ref: null },
});

beforeAll(() => {
  // jsdom has no modal <dialog> support.
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
});

afterEach(() => vi.restoreAllMocks());

describe("memory helpers", () => {
  it("parses paths and flags ones outside the workspace", () => {
    expect(parsePaths("src/a.py, src/a.py\n docs/ \n")).toEqual(["src/a.py", "docs/"]);
    expect(pathProblem("src/a.py")).toBeNull();
    expect(pathProblem("/etc/passwd")).toMatch(/relative/);
    expect(pathProblem("C:\\x")).toMatch(/relative/);
    expect(pathProblem("a/../../b")).toMatch(/outside/);
    expect(draftProblems(EMPTY_DRAFT).title).toBeDefined();
    expect(draftProblems({ ...EMPTY_DRAFT, title: "x", pathsText: "../up" }).paths).toMatch(/outside/);
    expect(toInput({ ...EMPTY_DRAFT, title: " T ", pathsText: "a\nb" })).toMatchObject({
      title: "T",
      paths: ["a", "b"],
    });
    expect(sourceLabel(PROPOSAL.source)).toBe("Coder");
    expect(sourceLabel({ ...PROPOSAL.source, ref: "pytest" })).toBe("Coder · pytest");
  });
});

describe("MemoryView", () => {
  it("lists what agents see, surfaces proposals and confirms them", async () => {
    const list = vi.spyOn(api, "listMemory").mockImplementation(async (_ws, filters = {}) => ({
      engine: "python",
      items: filters.status === "proposed" ? [PROPOSAL] : [item({}), PROPOSAL],
      proposed: 1,
    }));
    const update = vi.spyOn(api, "updateMemory").mockResolvedValue({ ...PROPOSAL, status: "active" });

    render(<MemoryView workspaces={workspaces} />);

    const rows = screen.getByRole("region", { name: "Memory items" });
    await within(rows).findByText("Auth uses JWT");
    // The proposal waits in its own band, not in the list agents see.
    expect(within(rows).queryByText("Tests need Redis")).toBeNull();
    const waiting = screen.getByRole("region", { name: "1 waiting for you" });
    expect(within(waiting).getByText("from Coder")).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith(WS.path, expect.objectContaining({ q: "" }));

    await userEvent.click(within(waiting).getByRole("button", { name: "Confirm “Tests need Redis”" }));
    expect(update).toHaveBeenCalledWith("m2", { status: "active" });
  });

  it("filters by kind and validates a new memory before saving", async () => {
    const list = vi
      .spyOn(api, "listMemory")
      .mockResolvedValue({ engine: "rust", items: [], proposed: 0 });
    const create = vi.spyOn(api, "createMemory").mockResolvedValue(item({ id: "m9" }));

    render(<MemoryView workspaces={workspaces} />);
    expect(await screen.findByText("Nothing remembered yet")).toBeInTheDocument();
    expect(screen.getByText("Ranked by the Rust engine")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Mistake" }));
    await waitFor(() =>
      expect(list).toHaveBeenCalledWith(WS.path, expect.objectContaining({ kind: "mistake" })),
    );
    expect(await screen.findByText("Nothing matches")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "New memory" }));
    await userEvent.click(screen.getByRole("button", { name: "Save memory" }));
    expect(await screen.findByText("Give it a one-line title.")).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText("Title"), "Never edit generated files");
    await userEvent.type(screen.getByLabelText("Files and folders"), "src/gen/");
    await userEvent.click(screen.getByRole("checkbox", { name: /Share with the project/ }));
    await userEvent.click(screen.getByRole("button", { name: "Save memory" }));
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(
        WS.path,
        expect.objectContaining({
          title: "Never edit generated files",
          paths: ["src/gen/"],
          shared: true,
        }),
      ),
    );
  });

  it("previews recall with the reason for each item", async () => {
    vi.spyOn(api, "listMemory").mockResolvedValue({ engine: "python", items: [item({})], proposed: 0 });
    const recall = vi
      .spyOn(api, "previewRecall")
      .mockResolvedValue([{ item: item({}), score: 0.9, reason: "about src/auth/; mentions jwt" }]);

    render(<MemoryView workspaces={workspaces} />);
    await userEvent.type(screen.getByLabelText("Task"), "rotate jwt keys");
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));

    expect(await screen.findByText("about src/auth/; mentions jwt")).toBeInTheDocument();
    expect(recall).toHaveBeenCalledWith(WS.path, "rotate jwt keys", []);
  });
});

describe("memory in runs", () => {
  let seq = 0;
  const ev = (type: string, data: Record<string, unknown>): RunEvent => ({
    seq: ++seq,
    type,
    data,
    created_at: "2026-12-05T10:00:00+00:00",
  });

  it("turns memory events into entries and hides the memory tool calls", () => {
    const entries = buildTimeline([
      ev("memory.recalled", {
        agent_name: null,
        items: [{ id: "m1", title: "Auth uses JWT", kind: "decision", reason: "about src/auth/" }],
      }),
      ev("tool.call", { call_id: "c1", tool: "remember", arguments: {} }),
      ev("memory.written", {
        agent_name: "Coder",
        id: "m2",
        title: "Tests need Redis",
        kind: "fact",
        status: "proposed",
        reasons: ["confidence 0.30 is below 0.5"],
      }),
      ev("tool.result", { call_id: "c1", ok: true, output: "Saved" }),
      ev("tool.call", { call_id: "c2", tool: "remember", arguments: {} }),
      ev("tool.result", { call_id: "c2", ok: false, output: "kind must be one of …" }),
      ev("tool.call", {
        call_id: "c3",
        tool: "write_file",
        arguments: { path: "src/auth/jwt.py" },
        requires_approval: true,
        decisions: [{ id: "m1", title: "Auth uses JWT", body: "No sessions" }],
      }),
    ]);

    expect(entries.map((e) => (e.kind === "memory" ? `memory:${e.action}` : e.kind))).toEqual([
      "memory:recalled",
      "memory:written",
      "memory:failed",
      "tool",
    ]);
    const tool = entries[3];
    expect(tool.kind === "tool" && tool.decisions[0].title).toBe("Auth uses JWT");
  });

  it("shows recorded decisions in the approval gate", () => {
    render(
      <ApprovalGate
        approvalId="a1"
        tool="write_file"
        decisions={[{ id: "m1", title: "Auth uses JWT", body: "No sessions" }]}
      />,
    );
    expect(screen.getByText(/Recorded decisions about this file/)).toBeInTheDocument();
    expect(screen.getByText("Auth uses JWT")).toBeInTheDocument();
  });
});
