import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ClaimIssue } from "./ClaimIssue";

afterEach(() => vi.restoreAllMocks());

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("ClaimIssue", () => {
  it("sends nothing before the preview, then exactly the previewed choice", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      json({ repo: "octo/app", number: 3, comment: "", assignee: "o", label: "", digest: "d" }),
    );
    render(<ClaimIssue repo="octo/app" number={3} />);
    await userEvent.click(screen.getByText("Say on GitHub that work started"));
    expect(screen.getByRole("button", { name: "Preview" })).toBeDisabled();

    await userEvent.click(screen.getByRole("checkbox", { name: "Assign me" }));
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Assign o")).toBeInTheDocument();
    expect(calls).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(JSON.parse(String(calls.mock.calls[1][1]?.body))).toEqual({
      comment: "",
      assign: true,
      label: "",
      digest: "d",
    });
  });
});
