import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReviewPull } from "./ReviewPull";

afterEach(() => vi.restoreAllMocks());

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("ReviewPull", () => {
  it("shows the findings first and posts the text as the person left it", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/providers")) return json([{ id: "p", name: "Local" }]);
      if (url.endsWith("/draft")) {
        return json({ number: 9, sha: "abcd", title: "T", from_fork: true, body: "A", left_out: [] });
      }
      return json({ url: "u" });
    });
    render(<ReviewPull repo="octo/app" />);

    await userEvent.type(screen.getByRole("textbox", { name: "Pull request number" }), "9");
    await userEvent.click(await screen.findByRole("button", { name: "Review" }));
    const box = await screen.findByRole("textbox", { name: "Findings to post" });
    expect(calls.mock.calls.some(([u]) => String(u).endsWith("/9/review"))).toBe(false);
    await userEvent.type(box, "B");
    await userEvent.click(screen.getByRole("button", { name: "Post as a comment" }));

    const sent = calls.mock.calls.find(([u]) => String(u).endsWith("/9/review"));
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({ sha: "abcd", body: "AB" });
  });
});
