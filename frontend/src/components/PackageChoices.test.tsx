import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { PackagePreview } from "../api/types";
import { AgentPackages } from "./AgentPackages";

const PREVIEW = {
  document: "{}",
  package: {
    name: "writing",
    version: "2.0.0",
    description: "",
    author: "",
    license: "",
    digest: "d".repeat(64),
    signature: "unsigned",
    fingerprint: null,
    changelog: [],
    agents: [
      {
        key: "writer",
        name: "Writer",
        role: "executor",
        description: "",
        instructions: "",
        tools: [],
        recommended_permissions: { files: "ask", commands: "ask", github: "ask" },
        evals: 0,
      },
    ],
    skills: [],
    workflows: [],
    needs_acknowledgement: false,
  },
  installed: {
    version: "1.0.0",
    agents: [
      {
        key: "writer",
        name: "Writer",
        status: "changed",
        edited: true,
        fields: ["instructions"],
        added_tools: ["run_command"],
      },
    ],
    workflows: [],
  },
} as unknown as PackagePreview;

describe("updating a package", () => {
  afterEach(() => vi.restoreAllMocks());

  it("waits for an answer about your changes before installing", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listPackages").mockResolvedValue([]);
    vi.spyOn(api, "packageHub").mockResolvedValue([]);
    vi.spyOn(api, "previewPackage").mockResolvedValue(PREVIEW);
    const install = vi.spyOn(api, "installPackage").mockResolvedValue(PREVIEW.package);
    render(<AgentPackages agents={[]} providers={[]} onChanged={vi.fn()} />);

    await user.type(screen.getByLabelText("URL or GitHub path"), "owner/repo:w.agentpkg.json");
    await user.click(screen.getByRole("button", { name: "Review" }));

    expect(await screen.findByText(/more tools: run_command/)).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Install" });
    expect(button).toBeDisabled();
    await user.click(screen.getByLabelText("You changed Writer"));
    await user.click(await screen.findByRole("option", { name: "Keep mine" }));
    await user.click(button);

    expect(install).toHaveBeenCalledWith("{}", "d".repeat(64), undefined, {
      agent_choices: { writer: "keep" },
      workflow_choices: {},
      models: {},
      source: "owner/repo:w.agentpkg.json",
    });
  });
});
