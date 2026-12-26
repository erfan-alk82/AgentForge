import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ErasePanel } from "./ErasePanel";

const projects = [
  { id: "default", name: "Default", role: "owner", current: true },
] as unknown as Awaited<ReturnType<typeof api.projects>>;

describe("ErasePanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("deletes only after the name is typed", async () => {
    vi.spyOn(api, "projects").mockResolvedValue(projects);
    vi.spyOn(api, "me").mockResolvedValue({
      user_id: "u",
      name: "u",
      is_admin: false,
      mode: "users",
    });
    vi.spyOn(api, "previewErase").mockResolvedValue({
      scope: "project",
      confirm: "Default",
      counts: { runs: 3, chats: 0 },
      running: 0,
      remains: ["The audit log."],
    });
    const erase = vi.spyOn(api, "erase").mockResolvedValue({ counts: { runs: 3 } });
    const onErased = vi.fn();
    const user = userEvent.setup();
    render(<ErasePanel onErased={onErased} />);

    await user.click(await screen.findByRole("button", { name: /Default’s data/ }));
    expect(screen.queryByRole("button", { name: /installation/ })).toBeNull();
    expect(await screen.findByText("Tasks: 3")).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: "Delete everything" });
    await user.type(screen.getByLabelText(/to confirm/), "default");
    expect(confirm).toBeDisabled();
    await user.clear(screen.getByLabelText(/to confirm/));
    await user.type(screen.getByLabelText(/to confirm/), "Default");
    await user.click(confirm);

    await waitFor(() => expect(onErased).toHaveBeenCalled());
    expect(erase).toHaveBeenCalledWith("project", "Default");
  });
});
