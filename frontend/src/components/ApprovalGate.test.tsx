import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalGate } from "./ApprovalGate";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("ApprovalGate", () => {
  it("explains why this action needs review", () => {
    render(<ApprovalGate approvalId="a1" tool="write_file" approvalReason="Protected file" />);
    expect(screen.getByText("Protected file")).toBeInTheDocument();
  });

  it("shows project memory warnings for the file", () => {
    render(
      <ApprovalGate
        approvalId="ap1"
        tool="edit_file"
        warnings={["projectmem precheck: auth.py\n  [WARN] 1 unresolved issue on this file"]}
      />,
    );
    expect(screen.getByText(/Project memory has warnings/)).toBeInTheDocument();
    expect(screen.getByText(/1 unresolved issue on this file/)).toBeInTheDocument();
  });

  afterEach(() => vi.restoreAllMocks());

  it("never takes focus, so stray keystrokes cannot approve", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "ap1" }));
    render(<ApprovalGate approvalId="ap1" tool="run_command" />);

    expect(screen.getByRole("button", { name: /approve/i })).not.toHaveFocus();
    await userEvent.keyboard("a {Enter}");

    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(/approval needed/i);
  });

  it("sends the decision with the optional note", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "ap1" }));
    render(<ApprovalGate approvalId="ap1" tool="run_command" />);

    const approve = screen.getByRole("button", { name: /approve/i });
    await userEvent.type(screen.getByLabelText(/note for the agent/i), "go ahead");
    await userEvent.click(approve);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/approvals/ap1",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "approve", reason: "go ahead" }),
      }),
    );
    expect(approve).toBeDisabled();
  });

  it("supports the R shortcut once focused and shows server errors", async () => {
    const error = { error: { code: "approval_not_pending", message: "Approval is no longer pending." } };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(error, 409));
    render(<ApprovalGate approvalId="ap1" tool="write_file" />);

    screen.getByRole("button", { name: /reject/i }).focus();
    await userEvent.keyboard("r");

    expect(await screen.findByRole("alert")).toHaveTextContent("no longer pending");
    expect(screen.getByRole("button", { name: /reject/i })).toBeEnabled();
  });
});
