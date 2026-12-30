import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../api/client";
import type { ProjectTask, Provider, Spec, Workspace, WorkspaceOverview } from "../api/types";
import { forget } from "../lib/persist";
import { rememberSpec } from "../lib/specs";
import { SpecsView } from "./SpecsView";

vi.mock("../hooks/useProjectEvents", () => ({ useProjectEvents: vi.fn() }));

const base: Spec = {
  id: "s1",
  title: "Export customers",
  request: "Export customers",
  status: "clarifying",
  updated_at: "2026-01-01T00:00:00Z",
  feedback: [],
  rounds: [{ questions: [{ text: "Who may run it?", choices: ["Admins"] }], answers: [] }],
  content: "# Export customers\n",
};
const drafted: Spec = {
  ...base,
  status: "drafted",
  rounds: [],
  path: "docs/specs/export.md",
  version: 1,
  content: "# Export customers\n\n## Goal\n\nA **fast** export <b>now</b>\n",
};
const task: ProjectTask = {
  id: "t1",
  spec_id: "s1",
  title: "Add the writer",
  detail: "",
  status: "todo",
  depends_on: [],
  run_id: null,
  ready: true,
};

function show(
  specs: Spec[],
  tasks: ProjectTask[] = [],
  setup: { providers: Provider[]; workspaces: Workspace[] } = { providers: [], workspaces: [] },
) {
  const listSpecs = vi.spyOn(api, "listSpecs").mockResolvedValue(specs);
  vi.spyOn(api, "listTasks").mockResolvedValue(tasks);
  vi.spyOn(api, "listProviders").mockResolvedValue(setup.providers);
  vi.spyOn(api, "listWorkspaces").mockResolvedValue(setup.workspaces);
  render(<SpecsView />);
  return listSpecs;
}

describe("Specs", () => {
  beforeEach(() => rememberSpec("s1"));
  afterEach(() => {
    vi.restoreAllMocks();
    [
      "specs.selected",
      "specs.tab",
      "specs.board",
      "specs.answers.s1.1",
      "specs.edit.s1.1",
      "specs.reason.s1.1",
    ].forEach(forget);
  });

  it("says which question is unanswered, and sends the answers when all are there", async () => {
    const answer = vi.spyOn(api, "answerSpec").mockResolvedValue(base);
    show([base]);
    const send = await screen.findByRole("button", { name: "Send answers" });

    await userEvent.click(send);
    const field = screen.getByRole("textbox", { name: "Who may run it?" });
    expect(field).toHaveFocus();
    expect(field).toBeInvalid();
    expect(answer).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Admins" }));
    await userEvent.click(send);
    expect(answer).toHaveBeenCalledWith("s1", ["Admins"]);
  });

  it("shows the spec as a document, without running any HTML in it", async () => {
    show([drafted]);

    expect(await screen.findByRole("heading", { name: "Goal" })).toBeInTheDocument();
    expect(screen.getByText("fast").tagName).toBe("STRONG");
    expect(screen.getByText(/<b>now<\/b>/)).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "Export customers" })).toHaveLength(1);
  });

  it("loads the spec again when approving finds that its file changed", async () => {
    vi.spyOn(api, "approveSpec").mockRejectedValue(
      new ApiError(409, "spec_changed", "The spec file changed. It needs sign-off again."),
    );
    const listSpecs = show([drafted]);
    const approve = await screen.findByRole("button", { name: "Approve spec and plan" });
    listSpecs.mockResolvedValue([
      { ...drafted, version: 2, content: "# Export customers\n\nEdited elsewhere\n" },
    ]);

    await userEvent.click(approve);

    expect(await screen.findByText("Edited elsewhere")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("The spec file changed.");
  });

  it("sends a spec back only with a reason", async () => {
    const reject = vi.spyOn(api, "rejectSpec").mockResolvedValue(drafted);
    show([drafted]);
    await userEvent.click(await screen.findByRole("button", { name: "Ask for changes" }));
    const field = screen.getByRole("textbox", { name: "What should change?" });

    await userEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(field).toBeInvalid();
    expect(reject).not.toHaveBeenCalled();

    await userEvent.type(field, "Add Excel");
    await userEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(reject).toHaveBeenCalledWith("s1", "Add Excel");
  });

  it("asks before an edit is thrown away", async () => {
    show([drafted]);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await userEvent.click(await screen.findByRole("button", { name: "Edit the spec" }));
    const field = screen.getByRole("textbox", { name: "Spec text" });
    await userEvent.type(field, "More");

    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(field).toBeInTheDocument();

    confirm.mockReturnValue(true);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(field).not.toBeInTheDocument());
  });

  it("goes from an approved spec to its tasks on the board", async () => {
    const approved: Spec = { ...drafted, status: "approved" };
    const other: Spec = { ...approved, id: "s2", title: "Import customers" };
    show(
      [approved, other],
      [task, { ...task, id: "t2", spec_id: "s2", title: "Add the reader" }],
    );
    const planned = await screen.findByRole("list", { name: "Planned tasks" });
    expect(within(planned).getByText("Add the writer")).toBeInTheDocument();
    expect(within(planned).queryByText("Add the reader")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Open the task board" }));

    expect(await screen.findByRole("button", { name: "Start Add the writer" })).toBeInTheDocument();
    expect(screen.queryByText("Add the reader")).not.toBeInTheDocument();
  });

  it("says where tasks come from when there are none", async () => {
    show([base]);
    await userEvent.click(await screen.findByRole("tab", { name: /Tasks/ }));

    expect(await screen.findByRole("heading", { name: "No tasks yet" })).toBeInTheDocument();
  });

  it("doesn't start a spec in a folder without git", async () => {
    const providers = [{ id: "p1", name: "Local", model: "m" } as Provider];
    const workspaces = [
      { id: "w1", name: "Default", path: "/w", is_default: true, created_at: "", last_used_at: null },
    ];
    vi.spyOn(api, "workspaceOverview").mockResolvedValue({
      exists: true,
      git: null,
    } as WorkspaceOverview);
    show([], [], { providers, workspaces });

    expect(await screen.findByText(/not a git repository/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start spec" })).toBeDisabled();
  });
});
