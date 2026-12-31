import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { PausedTasks } from "./PausedTasks";

afterEach(() => { vi.restoreAllMocks(); });

it("offers Continue only for a paused task with saved progress", async () => {
  const paused = { reason: "paused_by_person", until: null };
  vi.spyOn(api, "listRuns").mockResolvedValue([
    { id: "1", status: "failed", task: "Saved", paused, resumable: true },
    { id: "2", status: "failed", task: "Missing", paused, resumable: false },
    { id: "3", status: "running", task: "Stale", paused, resumable: true },
  ] as unknown as Run[]);
  render(<PausedTasks />);
  expect(await screen.findByRole("button", { name: "Continue Saved" })).toBeVisible();
  expect(screen.getByRole("link", { name: "View task" })).toHaveAttribute("href", "#/runs/2");
  expect(screen.queryByText("Stale")).toBeNull();
});
