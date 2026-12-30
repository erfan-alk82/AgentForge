import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { ContinueDrawer } from "./ContinueDrawer";

const RUN = {
  id: "r1",
  permissions: { files: "ask", commands: "ask", github: "ask" },
} as unknown as Run;

describe("continuing a stopped task", () => {
  afterEach(() => vi.restoreAllMocks());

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
