import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UpdateBranch } from "./UpdateBranch";

afterEach(() => vi.restoreAllMocks());

const PLAN = { branch: "b", base: "main", behind: 2, unpushed: 0, merging: false, digest: "d" };

describe("UpdateBranch", () => {
  it("offers an agent instead of a merge when there are conflicts", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify({ ...PLAN, conflicts: true }), {
          headers: { "content-type": "application/json" },
        }),
    );
    render(<UpdateBranch runId="r" />);

    await userEvent.click(screen.getByRole("button", { name: "Update branch" }));

    expect(await screen.findByRole("button", { name: "Resolve with an agent" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Merge and push" })).toBeNull();
    expect(calls).toHaveBeenCalledTimes(1);
  });
});
