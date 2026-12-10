import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AddedTemplate, AgentTemplate } from "../api/types";
import { NO_REQUIREMENTS } from "../lib/requirements";
import { addedMessage, AgentTemplates } from "./AgentTemplates";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const RESEARCHER: AgentTemplate = {
  key: "researcher",
  name: "Researcher",
  role: "executor",
  description: "Reads and reports. Changes nothing.",
  instructions: "Research.",
  tools: ["read_file", "search_files"],
  max_steps: 30,
  suggested_skills: ["deep-research", "search-first"],
  read_only: true,
};

const ADDED: AddedTemplate = {
  agent: {
    id: "a1",
    name: "Researcher",
    role: "executor",
    provider_id: null,
    instructions: "Research.",
    tools: ["read_file", "search_files"],
    max_steps: 30,
    created_at: "2026-12-10T10:00:00+00:00",
    description: "Reads and reports.",
    skills: ["s1"],
    requirements: NO_REQUIREMENTS,
  },
  attached_skills: ["deep-research"],
  missing_skills: ["search-first"],
};

describe("AgentTemplates", () => {
  afterEach(() => vi.restoreAllMocks());

  it("explains attached and missing skills", () => {
    expect(addedMessage(ADDED)).toBe(
      "Added Researcher. Attached skills: deep-research. Not installed yet: search-first. Install them on the Skills page.",
    );
    expect(addedMessage({ ...ADDED, attached_skills: [], missing_skills: [] })).toBe("Added Researcher.");
  });

  it("adds a template in one click and reports the result", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json(ADDED, 201));
    const onAdded = vi.fn();
    render(<AgentTemplates templates={[RESEARCHER]} onAdded={onAdded} />);

    expect(screen.getByText("Read-only")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add Researcher" }));

    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/api\/v1\/agents\/templates\/researcher$/);
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
    expect(await screen.findByText(/Added Researcher\./)).toBeInTheDocument();
    expect(onAdded).toHaveBeenCalledWith(ADDED);
  });

  it("shows the server's error and does not report success", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({ error: { code: "template_not_found", message: "Agent template not found." } }, 404),
    );
    const onAdded = vi.fn();
    render(<AgentTemplates templates={[RESEARCHER]} onAdded={onAdded} />);

    await userEvent.click(screen.getByRole("button", { name: "Add Researcher" }));

    expect(await screen.findByText("Agent template not found.")).toBeInTheDocument();
    expect(onAdded).not.toHaveBeenCalled();
  });
});
