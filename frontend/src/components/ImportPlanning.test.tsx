import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ImportPlanning } from "./ImportPlanning";

describe("ImportPlanning", () => {
  it("imports an epic by its number", async () => {
    vi.spyOn(api, "planning").mockResolvedValue({ milestones: [], projects: null });
    vi.spyOn(api, "listProviders").mockResolvedValue([{ id: "p", name: "Local" }] as Awaited<
      ReturnType<typeof api.listProviders>
    >);
    const send = vi.spyOn(api, "importPlanning").mockResolvedValue([{ id: "t" }]);
    render(<ImportPlanning repo="octo/app" />);

    await userEvent.type(await screen.findByLabelText("Or an epic: its issue number"), "9");
    await userEvent.click(screen.getByRole("button", { name: "Add to the task board" }));

    await waitFor(() =>
      expect(send).toHaveBeenCalledWith("octo/app", { provider_id: "p", epic: 9 }),
    );
  });
});
