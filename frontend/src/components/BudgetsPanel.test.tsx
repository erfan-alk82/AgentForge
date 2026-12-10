import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import type { Budgets, ProviderLimits } from "../api/types";
import { dailyMeters, EMPTY_LIMITS, formatAmount, parseLimits, toLimitsDraft, type LimitsDraft } from "../lib/limits";
import { BudgetsPanel } from "./BudgetsPanel";
import { ProviderLimitsFields } from "./ProviderLimitsFields";

const NONE: ProviderLimits = {
  requests_per_minute: null,
  tokens_per_day: null,
  cost_per_day: null,
  tokens_per_run: null,
  cost_per_run: null,
};

describe("limits helpers", () => {
  it("parses the draft and names the first bad field", () => {
    expect(parseLimits(EMPTY_LIMITS)).toEqual(NONE);
    expect(parseLimits({ ...EMPTY_LIMITS, tokens_per_day: "50000", cost_per_run: "0.5" })).toEqual({
      ...NONE,
      tokens_per_day: 50000,
      cost_per_run: 0.5,
    });
    expect(parseLimits({ ...EMPTY_LIMITS, requests_per_minute: "1.5" })).toMatch(/^Requests per minute: enter a whole number/);
    expect(parseLimits({ ...EMPTY_LIMITS, cost_per_day: "0" })).toMatch(/^Cost per day/);
    expect(toLimitsDraft({ ...NONE, tokens_per_run: 9000 }).tokens_per_run).toBe("9000");
  });

  it("builds meters only for daily budgets that are set", () => {
    const today = { requests: 3, input_tokens: 600, output_tokens: 400, cost: 0.6 };
    expect(dailyMeters(NONE, today)).toEqual([]);
    const meters = dailyMeters({ ...NONE, tokens_per_day: 800, cost_per_day: 2 }, today);
    expect(meters.map((m) => [m.label, m.share])).toEqual([
      ["Tokens today", 1],
      ["Cost today", 0.3],
    ]);
    expect(formatAmount(0.6, "USD")).toBe("$0.600");
    expect(formatAmount(12000, "tokens")).toBe("12,000");
  });
});

describe("BudgetsPanel", () => {
  it("shows usage against budgets and skips idle providers without limits", () => {
    const data: Budgets = {
      day: "2026-12-10",
      providers: [
        {
          provider_id: "a",
          name: "OpenAI",
          model: "gpt-4o-mini",
          limits: { ...NONE, tokens_per_day: 1000, requests_per_minute: 30 },
          today: { requests: 2, input_tokens: 700, output_tokens: 300, cost: 0 },
          priced: true,
        },
        { provider_id: "b", name: "Idle", model: "m", limits: NONE, today: { requests: 0, input_tokens: 0, output_tokens: 0, cost: 0 }, priced: false },
      ],
    };
    render(<BudgetsPanel data={data} />);

    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(1);
    expect(within(rows[0]).getByRole("meter", { name: "OpenAI: tokens today" })).toHaveAttribute("aria-valuenow", "100");
    expect(within(rows[0]).getByText("Used up")).toBeInTheDocument();
    expect(within(rows[0]).getByText(/30 requests\/min/)).toBeInTheDocument();
  });

  it("has an empty state", () => {
    render(<BudgetsPanel data={{ day: "2026-12-10", providers: [] }} />);
    expect(screen.getByText(/no model calls today/i)).toBeInTheDocument();
  });
});

function Harness({ isPriced }: { isPriced: boolean }) {
  const [draft, setDraft] = useState<LimitsDraft>(EMPTY_LIMITS);
  return <ProviderLimitsFields draft={draft} onChange={setDraft} isPriced={isPriced} />;
}

describe("ProviderLimitsFields", () => {
  it("edits limits and warns when prices are unknown", async () => {
    render(<Harness isPriced={false} />);
    await userEvent.click(screen.getByText("Set limits"));
    const field = screen.getByLabelText("Tokens per day");
    await userEvent.type(field, "5000");
    expect(field).toHaveValue("5000");
    expect(screen.getByText(/prices aren.t known/i)).toBeInTheDocument();
  });
});
