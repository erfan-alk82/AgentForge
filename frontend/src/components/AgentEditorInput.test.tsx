import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AgentInput } from "../api/types";
import { NO_REQUIREMENTS } from "../lib/requirements";
import { AgentEditor } from "./AgentEditor";

const AGENT: AgentInput = {
  name: "Coder",
  role: "executor",
  provider_id: null,
  instructions: "",
  tools: [],
  max_steps: 25,
  description: "",
  skills: [],
  requirements: NO_REQUIREMENTS,
};

function open(onClose = vi.fn()) {
  render(
    <AgentEditor agent={AGENT} providers={[]} tools={[]} skills={[]} onSave={vi.fn()} onClose={onClose} />,
  );
  return onClose;
}

describe("AgentEditor input", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lets the turns field be cleared and typed again", async () => {
    const user = userEvent.setup();
    open();
    const turns = screen.getByLabelText("Max turns");

    await user.clear(turns);
    await user.type(turns, "40");

    expect(turns).toHaveValue(40);
  });

  it("asks before discarding changes, and closes at once without any", async () => {
    const user = userEvent.setup();
    // Without a mounted ConfirmHost, confirmAction asks the browser.
    const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
    const onClose = open();

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(ask).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Name"), " two");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(ask).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
