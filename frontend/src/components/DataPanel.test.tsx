import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { DataPanel } from "./DataPanel";

const project = (role: string) =>
  [{ id: "default", name: "Default", role, current: true }] as unknown as Awaited<
    ReturnType<typeof api.projects>
  >;

const off = { run_events_days: null, runs_days: null, chats_days: null };

describe("DataPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows what a rule deletes and saves only after confirming", async () => {
    vi.spyOn(api, "projects").mockResolvedValue(project("owner"));
    vi.spyOn(api, "getRetention").mockResolvedValue(off);
    vi.spyOn(api, "previewRetention").mockResolvedValue({
      events: 7,
      runs: 2,
      chats: 0,
      chat_messages: 0,
    });
    const save = vi.spyOn(api, "setRetention").mockResolvedValue({
      events: 7,
      runs: 2,
      chats: 0,
      chat_messages: 0,
    });
    const ask = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    render(<DataPanel />);

    await user.type(await screen.findByLabelText(/finished tasks after/i), "30");
    const button = screen.getByRole("button", { name: "Save retention" });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(ask.mock.calls[0]?.[0]).toContain("2 tasks, 7 timeline entries");
    expect(save).not.toHaveBeenCalled();

    await user.click(button);
    await waitFor(() => expect(save).toHaveBeenCalledWith({ ...off, runs_days: 30 }));
  });

  it("is hidden from someone who doesn't own the project", async () => {
    const projects = vi.spyOn(api, "projects").mockResolvedValue(project("member"));
    const { container } = render(<DataPanel />);
    await waitFor(() => expect(projects).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
