import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Run } from "../api/types";
import { Topbar } from "./Topbar";

describe("Topbar", () => {
  it("names the approval link in full, also where a phone shows only the number", () => {
    const runs = ["a", "b"].map((id) => ({ id, task: "Demo", status: "awaiting_approval" })) as Run[];
    render(<Topbar route={{ name: "new" } as never} runs={runs} isNavOpen={false} onOpenNav={vi.fn()} />);
    expect(screen.getByRole("link", { name: "2 tasks need approval" })).toBeInTheDocument();
  });
});
