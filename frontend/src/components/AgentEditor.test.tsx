import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { AgentInput, RunEvent } from "../api/types";
import { hasRequirements, NO_REQUIREMENTS, parsePrice } from "../lib/requirements";
import { buildTimeline } from "../lib/timeline";
import { AgentEditor } from "./AgentEditor";

const BLANK: AgentInput = {
  name: "Private coder",
  role: "executor",
  provider_id: null,
  instructions: "",
  tools: ["read_file"],
  max_steps: 25,
  description: "",
  skills: [],
  requirements: NO_REQUIREMENTS,
};

function open(agent: AgentInput, onSave = vi.fn().mockResolvedValue(undefined)) {
  render(<AgentEditor agent={agent} providers={[]} tools={[]} skills={[]} onSave={onSave} onClose={() => {}} />);
  return onSave;
}

describe("model requirements", () => {
  it("parses prices and detects empty requirements", () => {
    expect(parsePrice("")).toBeNull();
    expect(parsePrice(" 2.5 ")).toBe(2.5);
    expect(parsePrice("-1")).toBeUndefined();
    expect(parsePrice("abc")).toBeUndefined();
    expect(hasRequirements(NO_REQUIREMENTS)).toBe(false);
    expect(hasRequirements({ ...NO_REQUIREMENTS, min_context: 128000 })).toBe(true);
  });

  it("shows why a model was picked in the timeline", () => {
    const events: RunEvent[] = [
      { seq: 1, type: "run.started", data: { workspace: "/w" }, created_at: "" },
      {
        seq: 2,
        type: "model.selected",
        data: { agent_name: "Coder", provider_name: "Ollama", model: "llama3", reason: "Picked Ollama." },
        created_at: "",
      },
    ];
    expect(buildTimeline(events)[1]).toEqual({
      kind: "model",
      key: "2",
      agentName: "Coder",
      model: "Ollama · llama3",
      reason: "Picked Ollama.",
    });
  });

  it("saves requirements when picking by requirements", async () => {
    const onSave = open(BLANK);

    expect(screen.queryByText("Requirements")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Model"));
    await userEvent.click(screen.getByRole("option", { name: "Pick by requirements" }));
    expect(screen.getByRole("checkbox", { name: /tool calling/i })).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: /local only/i }));
    await userEvent.click(screen.getByLabelText("Context window"));
    await userEvent.click(screen.getByRole("option", { name: "128K tokens or more" }));

    const price = screen.getByLabelText(/max input price/i);
    await userEvent.type(price, "-1");
    expect(screen.getByText(/enter a price from 0 to 1000/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create agent" }));
    expect(onSave).not.toHaveBeenCalled();

    await userEvent.clear(price);
    await userEvent.type(price, "3");
    await userEvent.click(screen.getByRole("button", { name: "Create agent" }));
    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({
        provider_id: null,
        requirements: { tool_calling: true, local_only: true, min_context: 128000, max_input_price: 3 },
      }),
    );
  });

  it("drops requirements when switching back to the task's model", async () => {
    const onSave = open({ ...BLANK, requirements: { ...NO_REQUIREMENTS, local_only: true } });

    expect(screen.getByLabelText("Model")).toHaveTextContent("Pick by requirements");
    await userEvent.click(screen.getByLabelText("Model"));
    await userEvent.click(screen.getByRole("option", { name: "Use the task's model" }));
    await userEvent.click(screen.getByRole("button", { name: "Create agent" }));

    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ requirements: NO_REQUIREMENTS }));
  });

  it("asks for at least one requirement", async () => {
    const onSave = open(BLANK);
    await userEvent.click(screen.getByLabelText("Model"));
    await userEvent.click(screen.getByRole("option", { name: "Pick by requirements" }));
    await userEvent.click(screen.getByRole("checkbox", { name: /tool calling/i }));
    await userEvent.click(screen.getByRole("button", { name: "Create agent" }));

    expect(screen.getByRole("alert")).toHaveTextContent(/choose at least one requirement/i);
    expect(onSave).not.toHaveBeenCalled();
  });
});

describe("memory tools", () => {
  it("shows recall and remember as always on, apart from the choosable tools", () => {
    const tools = [
      { name: "read_file", description: "Read a file.", requires_approval: false, integration: null },
      { name: "remember", description: "Record something.", requires_approval: false, integration: "memory" },
    ];
    render(<AgentEditor agent={BLANK} providers={[]} tools={tools} skills={[]} onSave={vi.fn()} onClose={() => {}} />);

    const memory = screen.getByRole("region", { name: "Memory tools" });
    const box = within(memory).getByRole("checkbox", { name: /remember/ });
    expect(box).toBeChecked();
    expect(box).toBeDisabled();
    const workspace = screen.getByRole("region", { name: "Workspace tools" });
    expect(within(workspace).queryByText("remember")).not.toBeInTheDocument();
    expect(within(memory).getByRole("link", { name: "Memory page" })).toHaveAttribute("href", "#/memory");
  });
});
