import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../api/client";
import type { Run } from "../api/types";
import { ContinueDrawer } from "./ContinueDrawer";

const RUN = {
  id: "r1",
  permissions: { files: "ask", commands: "ask", github: "ask" },
} as unknown as Run;

describe("continuing a stopped task", () => {
  afterEach(() => vi.restoreAllMocks());

  it("refreshes the preview after a concurrent retry and prevents duplicate submissions", async () => {
    vi.spyOn(api, "listProviders").mockResolvedValue([]);
    vi.spyOn(api, "continuation").mockResolvedValueOnce({
      can_continue: true, why_not: null, error_code: null, error: null, suggestion: null,
      steps: [], changed_files: [], changed_count: 0, folder_checked: true,
      next_retry_at: "2026-12-01T10:00:00Z",
    }).mockResolvedValueOnce({
      can_continue: false, why_not: "Already running.", error_code: null, error: null,
      suggestion: null, steps: [], changed_files: [], changed_count: 0, folder_checked: true,
    });
    const resume = vi.spyOn(api, "resumeRun").mockRejectedValue(
      new ApiError(409, "run_not_resumable", "This task is already being continued."),
    );
    render(<ContinueDrawer run={RUN} onClose={vi.fn()} onContinued={vi.fn()} />);
    expect(await screen.findByText(/Automatic retry eligible/)).toBeVisible();
    await userEvent.dblClick(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Already running.")).toBeVisible();
    expect(resume).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  });

  it("waits for a yes when the folder changed", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listProviders").mockResolvedValue([]);
    vi.spyOn(api, "continuation").mockResolvedValue({
      can_continue: true,
      why_not: null,
      error_code: "provider_quota",
      error: "Quota used up.",
      suggestion: "Continue with another model.",
      steps: [{ node: "plan", name: "Planner", state: "finished" }],
      changed_files: ["notes.md"],
      changed_count: 1,
      folder_checked: true,
    });
    const resume = vi.spyOn(api, "resumeRun").mockResolvedValue(RUN);
    const done = vi.fn();
    render(<ContinueDrawer run={RUN} onClose={vi.fn()} onContinued={done} />);

    expect(await screen.findByText("notes.md")).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Continue", hidden: true });
    await user.click(button);
    expect(resume).not.toHaveBeenCalled();
    expect(screen.getByText(/then tick this box/)).toBeInTheDocument();
    await user.click(screen.getByLabelText("Continue with the folder as it is now"));
    await user.click(button);

    expect(resume).toHaveBeenCalledWith("r1", { scope: "all", accept_changes: true });
    expect(done).toHaveBeenCalledWith(RUN);
  });

  it("offers to try again when the check fails", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listProviders").mockResolvedValue([]);
    vi.spyOn(api, "continuation")
      .mockRejectedValueOnce(new Error("Down"))
      .mockResolvedValue({ can_continue: false, why_not: "It is finished.", steps: [] } as never);
    render(<ContinueDrawer run={RUN} onClose={vi.fn()} onContinued={vi.fn()} />);

    await user.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByText("It is finished.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  });
});
