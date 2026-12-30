import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { PullReview, Run } from "../api/types";
import { ReviewComments } from "./ReviewComments";

const thread = (id: number, trusted: boolean) => ({
  id,
  path: "src/app.ts",
  line: null,
  trusted,
  comments: [{ author: "mira", body: `Comment ${id}` }],
});
const REVIEW: PullReview = {
  url: "https://github.com/octo/app/pull/9",
  threads: [thread(1, true), thread(2, false)],
  reviews: [{ author: "mira", state: "CHANGES_REQUESTED", body: "Almost." }],
};

const open = async () => {
  const user = userEvent.setup();
  render(<ReviewComments runId="r1" />);
  await user.click(screen.getByRole("button", { name: "Review comments" }));
  return user;
};

afterEach(() => vi.restoreAllMocks());

describe("review comments", () => {
  it("hands over the trusted threads, and others only when chosen", async () => {
    vi.spyOn(api, "pullReview").mockResolvedValue(REVIEW);
    const address = vi.spyOn(api, "addressComments").mockResolvedValue({ id: "r2" } as Run);
    const user = await open();

    expect(await screen.findByText("Changes requested")).toBeInTheDocument();
    const [first, second] = screen.getAllByRole("checkbox", { name: "src/app.ts" });
    expect(first).toBeChecked();
    expect(second).not.toBeChecked();
    expect(second).toHaveAccessibleDescription(/can’t write to the repository/);

    await user.click(first);
    await user.click(screen.getByRole("button", { name: "Address 0 comments" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose at least one comment.");
    expect(address).not.toHaveBeenCalled();

    await user.click(second);
    await user.click(screen.getByRole("button", { name: "Address 1 comment" }));
    expect(address).toHaveBeenCalledWith("r1", [2], "");
  });

  it("says that nobody has reviewed yet", async () => {
    vi.spyOn(api, "pullReview").mockResolvedValue({ ...REVIEW, threads: [], reviews: [] });
    await open();

    expect(await screen.findByText("No review yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Address/ })).toBeNull();
  });
});
