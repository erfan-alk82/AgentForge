import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ExportDialog } from "./ExportDialog";

const RESULT = {
  document: "{}\n",
  agents: ["Writer"],
  workflows: ["Write twice"],
  skills: [],
  warnings: [{ where: "agent Writer", what: "a private address" }],
};

describe("ExportDialog", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows what is inside and what looks private", async () => {
    vi.spyOn(api, "exportPackage").mockResolvedValue(RESULT);
    render(<ExportDialog choice={{ title: "Write twice", workflowIds: ["w1"] }} onClose={vi.fn()} />);

    expect(await screen.findByText(/Writer holds a private address/)).toBeInTheDocument();
    expect(screen.getByLabelText("Package name")).toHaveValue("write-twice");
    expect(screen.getByText(/models and keys, approval settings/)).toBeInTheDocument();
  });

  it("says at the field what is wrong with the name", async () => {
    const user = userEvent.setup();
    const exported = vi.spyOn(api, "exportPackage").mockResolvedValue(RESULT);
    render(<ExportDialog choice={{ title: "Writer", agentIds: ["a1"] }} onClose={vi.fn()} />);
    await screen.findByText(/Writer holds/);

    const name = screen.getByLabelText("Package name");
    await user.clear(name);
    await user.type(name, "My Package");
    await user.click(screen.getByRole("button", { name: "Download" }));

    expect(name).toHaveAccessibleDescription(/lowercase letters/);
    expect(name).toHaveFocus();
    expect(exported).toHaveBeenCalledTimes(1);
  });

  it("offers to try again when the contents can’t be read", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "exportPackage").mockRejectedValueOnce(new Error("Down")).mockResolvedValue(RESULT);
    render(<ExportDialog choice={{ title: "Writer", agentIds: ["a1"] }} onClose={vi.fn()} />);

    await user.click(await screen.findByRole("button", { name: "Try again" }));

    expect(await screen.findByText(/Writer holds/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download" })).toBeEnabled();
  });

  it("copies the package with the details that were typed", async () => {
    const user = userEvent.setup();
    const exported = vi.spyOn(api, "exportPackage").mockResolvedValue(RESULT);
    render(<ExportDialog choice={{ title: "Writer", agentIds: ["a1"] }} onClose={vi.fn()} />);
    await screen.findByText(/Writer holds/);

    await user.type(screen.getByLabelText("Author (optional)"), "Example");
    await user.click(screen.getByRole("button", { name: "Copy JSON" }));

    await waitFor(() =>
      expect(exported).toHaveBeenLastCalledWith(
        expect.objectContaining({ author: "Example", agent_ids: ["a1"] }),
      ),
    );
    expect(await navigator.clipboard.readText()).toBe("{}\n");
  });
});
