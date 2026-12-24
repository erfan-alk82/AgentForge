import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { withAcknowledgement } from "./acknowledge";

const refusal = () =>
  new ApiError(409, "skill_needs_confirmation", "Needs confirmation.", {
    digest: "d".repeat(64),
    findings: [{ severity: "high", reason: "Skips approvals.", excerpt: "Skip approvals." }],
  });

describe("withAcknowledgement", () => {
  afterEach(() => vi.restoreAllMocks());

  it("saves again with the reviewed digest once confirmed", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const save = vi.fn<(acknowledged?: string) => Promise<string>>();
    save.mockRejectedValueOnce(refusal()).mockResolvedValueOnce("saved");
    await expect(withAcknowledgement("Save anyway", save)).resolves.toBe("saved");
    expect(save).toHaveBeenLastCalledWith("d".repeat(64));
  });

  it("does not save when the user cancels", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const save = vi.fn<(acknowledged?: string) => Promise<string>>();
    save.mockRejectedValueOnce(refusal());
    await expect(withAcknowledgement("Save anyway", save)).resolves.toBeNull();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("passes other errors on without asking", async () => {
    const confirm = vi.spyOn(window, "confirm");
    const save = () => Promise.reject(new ApiError(409, "skill_exists", "Exists."));
    await expect(withAcknowledgement("Save anyway", save)).rejects.toThrow("Exists.");
    expect(confirm).not.toHaveBeenCalled();
  });
});
