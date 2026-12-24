import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Project } from "../api/types";
import { CommandRulesForm } from "./CommandRulesPanel";

const PROJECT = {
  id: "p1",
  command_rules: [{ effect: "deny", pattern: "rm *", directory: "", network: false }],
} as unknown as Project;

describe("CommandRulesForm", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps a deny rule unless removing it is confirmed", async () => {
    const user = userEvent.setup();
    // Without a mounted ConfirmHost, confirmAction asks the browser.
    const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
    const save = vi.spyOn(api, "setCommandRules");
    render(<CommandRulesForm project={PROJECT} onSaved={() => {}} />);

    await user.click(screen.getByRole("button", { name: "Remove deny rule rm *" }));

    expect(ask).toHaveBeenCalled();
    expect(save).not.toHaveBeenCalled();
    expect(screen.getByText("rm *")).toBeInTheDocument();
  });

  it("points at the pattern when it is missing", async () => {
    const user = userEvent.setup();
    render(<CommandRulesForm project={PROJECT} onSaved={() => {}} />);

    await user.click(screen.getByRole("button", { name: "Add rule" }));

    expect(screen.getByRole("textbox", { name: "Command pattern" })).toHaveFocus();
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a command pattern.");
  });
});
