import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { PausePanel } from "./PausePanel";

const POLICY = { enabled: true, auto_continue: true, max_attempts: 3, max_hours: 24 };

afterEach(() => vi.restoreAllMocks());

describe("pause settings", () => {
  it("never saves an emptied number as 0", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "getPausePolicy").mockResolvedValue(POLICY);
    const save = vi.spyOn(api, "setPausePolicy").mockResolvedValue(POLICY);
    render(<PausePanel />);

    const times = await screen.findByLabelText("Times to try");
    await user.clear(times);
    await user.click(screen.getByRole("button", { name: "Save pause settings" }));

    expect(times).toHaveValue(null);
    expect(times).toHaveAccessibleDescription("Enter a whole number from 1 to 20.");
    expect(save).not.toHaveBeenCalled();

    await user.type(times, "5");
    await user.click(screen.getByRole("button", { name: "Save pause settings" }));
    expect(save).toHaveBeenCalledWith({ ...POLICY, max_attempts: 5 });
  });

  it("asks about continuing only while pausing is on", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "getPausePolicy").mockResolvedValue(POLICY);
    render(<PausePanel />);

    await user.click(await screen.findByLabelText("Pause tasks instead of failing them"));

    expect(screen.queryByLabelText("Continue by itself when the provider is back")).toBeNull();
  });
});
