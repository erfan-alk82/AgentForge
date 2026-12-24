import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RoutingReport } from "../api/types";
import { RoutingPanel } from "./RoutingPanel";

const REPORT: RoutingReport = {
  totals: { tasks: 2, completed: 1, cost: 0.5, cost_per_completed: 0.5 },
  rows: [
    {
      kind: "single_file",
      tier: "economy",
      models: ["small"],
      tasks: 2,
      passed: 1,
      checked: 2,
      attempts: 3,
      input_tokens: 900,
      output_tokens: 100,
      cost: null,
      cost_per_completed: null,
    },
  ],
  suggestions: [{ kind: "single_file", current: "economy", suggested: "mid", reason: "It often fails." }],
};

describe("RoutingPanel", () => {
  it("shows which tier passed for a kind of task and what is suggested", () => {
    render(<RoutingPanel data={REPORT} />);

    const row = screen.getByRole("row", { name: /One file with tests/ });
    expect(within(row).getByText(/1 of 2/)).toBeInTheDocument();
    expect(within(row).getByText("unknown")).toBeInTheDocument();
    expect(screen.getByText(/consider Mid instead of Low cost/)).toBeInTheDocument();
  });

  it("says so when nothing has been recorded", () => {
    render(
      <RoutingPanel
        data={{ totals: { tasks: 0, completed: 0, cost: 0, cost_per_completed: null }, rows: [], suggestions: [] }}
      />,
    );

    expect(screen.getByText(/Nothing recorded yet/)).toBeInTheDocument();
  });
});
