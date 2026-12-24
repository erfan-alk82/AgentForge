import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TaskBoard } from "./TaskBoard";

const held = {
  id: "t1",
  title: "Reset page",
  detail: "",
  status: "todo",
  depends_on: [],
  run_id: null,
  claimed_by: "sara",
  ready: false,
};

const mockTasks = () =>
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const body = String(input).endsWith("/release") ? held : [held];
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });

describe("TaskBoard", () => {
  afterEach(() => vi.restoreAllMocks());

  it("releases a held task only after the user confirms", async () => {
    const fetchMock = mockTasks();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const released = () =>
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/tasks/t1/release"));
    render(<TaskBoard />);
    const button = await screen.findByRole("button", { name: "Release Reset page" });

    await userEvent.click(button);
    expect(released()).toHaveLength(0);

    confirm.mockReturnValue(true);
    await userEvent.click(button);
    expect(released()).toHaveLength(1);
  });
});
