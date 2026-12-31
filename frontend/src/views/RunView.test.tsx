import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { RunView } from "./RunView";

vi.mock("../hooks/useRunEvents", () => ({
  useRunEvents: () => ({ events: [], state: "ended" }),
}));

const stopped = {
  id: "saved", task: "Keep progress", workspace: "/work", mode: "single",
  status: "failed", paused: { reason: "paused_by_person", until: null },
  resumable: true, agents: [], files: [], context_run_ids: [], skills: [],
  permissions: { files: "ask", commands: "ask", github: "ask" },
  updated_at: "2026-01-01T10:00:00Z",
} as unknown as Run;
const active: Run = {
  ...stopped, status: "running", paused: null, resumable: false, updated_at: "2026-01-01T10:01:00Z",
};
const props = { runId: "saved", providers: [], onStatusChange: vi.fn(), runs: [stopped] };

function setup(run: Run) {
  vi.spyOn(api, "runIssues").mockResolvedValue([]);
  vi.spyOn(api, "listProviders").mockResolvedValue([]);
  vi.spyOn(api, "continuation").mockResolvedValue({
    can_continue: true, why_not: null, error_code: null, error: null, suggestion: null,
    steps: [], changed_files: [], changed_count: 0, folder_checked: true,
  });
  return vi.spyOn(api, "getRun").mockResolvedValue(run);
}

afterEach(() => { vi.restoreAllMocks(); });

it("continues inline on the same task and focuses the current step", async () => {
  const user = userEvent.setup();
  const get = setup(stopped);
  const resume = vi.spyOn(api, "resumeRun").mockResolvedValue(active);
  render(<RunView {...props} />);
  await user.click(await screen.findByRole("button", { name: "Continue from here" }));
  const drawer = await screen.findByRole("dialog");
  get.mockResolvedValue(active);
  await user.click(await within(drawer).findByRole("button", { name: "Continue" }));
  await waitFor(() => expect(resume).toHaveBeenCalledTimes(1));
  expect(resume).toHaveBeenCalledWith("saved", { scope: "all" });
  expect(await screen.findByText(/Agent is working/)).toBeVisible();
  expect(screen.getByRole("region", { name: "Current task step" })).toHaveFocus();
});

it("refreshes a stopped task when another client continues it", async () => {
  const get = setup(stopped);
  const view = render(<RunView {...props} />);
  expect(await screen.findByText("Continue from here")).toBeVisible();
  get.mockResolvedValue(active);
  view.rerender(<RunView {...props} runs={[active]} />);
  expect(await screen.findByText(/Agent is working/)).toBeVisible();
  expect(screen.queryByText("Continue from here")).toBeNull();
});

it("does not offer checkpoint recovery for a non-resumable failure", async () => {
  setup({ ...stopped, paused: null, resumable: false });
  render(<RunView {...props} />);
  expect(await screen.findByText("Run again")).toBeVisible();
  expect(screen.queryByText("Continue from here")).toBeNull();
});
