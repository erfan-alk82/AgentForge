import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { SkillSuggestions } from "./SkillSuggestions";

const SUGGESTION = {
  source: "ecc",
  name: "react-patterns",
  description: "",
  reason: "package.json depends on react",
};

describe("SkillSuggestions", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows why a skill fits, installs nothing, and can be dismissed", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "skillSuggestions").mockResolvedValueOnce([SUGGESTION]).mockResolvedValue([]);
    const dismiss = vi.spyOn(api, "dismissSkillSuggestion").mockResolvedValue(undefined);
    const install = vi.spyOn(api, "installSkill");
    render(<SkillSuggestions workspaceId="w1" />);
    expect(await screen.findByText(/package\.json depends on react/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Dismiss react-patterns" }));
    expect(dismiss).toHaveBeenCalledWith("w1", "ecc", "react-patterns");
    await waitFor(() => expect(screen.queryByText("Suggested skills")).not.toBeInTheDocument());
    expect(install).not.toHaveBeenCalled();
  });

  it("stays quiet when nothing fits", async () => {
    const load = vi.spyOn(api, "skillSuggestions").mockResolvedValue([]);
    const { container } = render(<SkillSuggestions workspaceId="w1" />);
    await waitFor(() => expect(load).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
