import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { InboxItem } from "../api/types";
import { batchSummary, describeRequest, liveSelection, moveIndex } from "../lib/approvals";
import { ApprovalsView, folderName, summarizeResults } from "./ApprovalsView";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function item(id: string, tool: string, args: Record<string, unknown>, extra: Partial<InboxItem> = {}): InboxItem {
  return {
    id,
    run_id: `run-${id}`,
    tool,
    arguments: args,
    status: "pending",
    created_at: "2026-12-10T10:00:00+00:00",
    decided_at: null,
    run_task: `Task ${id}`,
    workspace: "D:/ws",
    run_status: "awaiting_approval",
    agent: null,
    node: null,
    preview: null,
    ...extra,
  };
}

const COMMAND = item("a1", "run_command", { command: "npm test" }, { agent: "executor" });
const WRITE = item("a2", "write_file", { path: "notes.md", content: "hello" });

/** Inbox GETs return `pages` in turn (last one repeats); batch POSTs return `results`. */
function mockServer(pages: InboxItem[][], results: unknown = []) {
  let page = 0;
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    if (String(input).endsWith("/api/v1/approvals/batch")) return json(results);
    // The page also asks for paused tasks and specs waiting for sign-off; none here.
    if (String(input).endsWith("/api/v1/runs")) return json([]);
    if (String(input).endsWith("/api/v1/specs")) return json([]);
    const body = pages[Math.min(page, pages.length - 1)];
    page += 1;
    return json(body);
  });
}

function batchCalls(fetchMock: ReturnType<typeof mockServer>) {
  return fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/batch"));
}

describe("approval helpers", () => {
  it("describes requests and summarizes batches", () => {
    expect(describeRequest(COMMAND)).toEqual({ verb: "Run command", target: "npm test" });
    expect(describeRequest(item("m", "mcp_github_search", {}))).toEqual({ verb: "MCP tool", target: "github_search" });
    expect(batchSummary("Approve", [COMMAND, WRITE])).toBe(
      "Approve 2 actions?\n• Run command npm test\n• Write file notes.md",
    );
    expect(summarizeResults("reject", [{ approval_id: "a", ok: true, status: "rejected", error: null }])).toBe(
      "Rejected 1 action.",
    );
    expect(
      summarizeResults("approve", [
        { approval_id: "a", ok: true, status: "approved", error: null },
        { approval_id: "b", ok: false, status: null, error: "gone" },
      ]),
    ).toMatch(/Approved 1 action\. 1 could not be decided/);
  });

  it("clamps moves and drops selections that are no longer pending", () => {
    expect(moveIndex(0, -1, 3)).toBe(0);
    expect(moveIndex(2, 1, 3)).toBe(2);
    expect(moveIndex(0, 1, 0)).toBe(-1);
    expect(liveSelection(new Set(["a1", "gone"]), [COMMAND, WRITE])).toEqual(["a1"]);
    expect(folderName("C:\\Users\\me\\code\\app")).toBe("app");
    expect(folderName("/home/me/app/")).toBe("app");
  });
});

describe("ApprovalsView", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows each request with its task, agent and what will happen", async () => {
    mockServer([[{ ...COMMAND, approval_reason: "Manual review required" }, WRITE]]);
    render(<ApprovalsView />);

    const rows = await screen.findAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("Manual review required")).toBeInTheDocument();
    expect(within(rows[0]).getByText("$ npm test")).toBeInTheDocument();
    expect(within(rows[0]).getByRole("link", { name: /task a1/i })).toHaveAttribute("href", "#/runs/run-a1");
    expect(within(rows[1]).getByText("hello")).toBeInTheDocument();
  });

  it("decides the focused row with a shortcut, but only once a row has focus", async () => {
    const fetchMock = mockServer([[COMMAND, WRITE], [WRITE]], [
      { approval_id: "a1", ok: true, status: "approved", error: null },
    ]);
    render(<ApprovalsView />);
    const [first] = await screen.findAllByRole("listitem");

    await userEvent.keyboard("a");
    expect(batchCalls(fetchMock)).toHaveLength(0);

    first.focus();
    await userEvent.keyboard("a");
    const [[, init]] = batchCalls(fetchMock);
    expect(JSON.parse(String(init?.body))).toEqual({ approval_ids: ["a1"], decision: "approve", reason: null });
    expect(await screen.findByText("Approved 1 action.")).toBeInTheDocument();
  });

  it("asks before approving a selection and does nothing when cancelled", async () => {
    const fetchMock = mockServer([[COMMAND, WRITE]]);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<ApprovalsView />);
    await screen.findAllByRole("listitem");

    const approveSelected = screen.getByRole("button", { name: /approve selected/i });
    expect(approveSelected).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /select all/i }));
    await userEvent.click(approveSelected);

    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Approve 2 actions?"));
    expect(batchCalls(fetchMock)).toHaveLength(0);
  });

  it("rejects the selected rows with the note, and moves with J", async () => {
    const fetchMock = mockServer([[COMMAND, WRITE], []], [
      { approval_id: "a2", ok: true, status: "rejected", error: null },
    ]);
    render(<ApprovalsView />);
    const [first] = await screen.findAllByRole("listitem");

    first.focus();
    await userEvent.keyboard("j");
    const second = screen.getAllByRole("listitem")[1];
    expect(second).toHaveFocus();
    await userEvent.keyboard("x");
    await userEvent.type(screen.getByLabelText(/note for the agents/i), "not now");
    await userEvent.click(screen.getByRole("button", { name: /reject selected/i }));

    const [[, init]] = batchCalls(fetchMock);
    expect(JSON.parse(String(init?.body))).toEqual({ approval_ids: ["a2"], decision: "reject", reason: "not now" });
    expect(await screen.findByText("Nothing to approve")).toBeInTheDocument();
  });
});
