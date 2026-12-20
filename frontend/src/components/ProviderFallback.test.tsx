import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Provider } from "../api/types";
import { ProviderForm } from "./ProviderForm";

function provider(id: string, name: string, extra: Partial<Provider> = {}): Provider {
  return {
    id,
    name,
    kind: "openai_compatible",
    base_url: "https://api.example.com/v1",
    model: "m",
    has_api_key: false,
    api_key_hint: null,
    created_at: "2026-12-10T10:00:00+00:00",
    overrides: { context_window: null, max_output_tokens: null, tool_calling: null, vision: null, streaming: null, input_price: null, output_price: null },
    fallback_provider_id: null,
    limits: { requests_per_minute: null, tokens_per_day: null, cost_per_day: null, tokens_per_run: null, cost_per_run: null },
    capabilities: {
      context_window: null, max_output_tokens: null, tool_calling: null, vision: null, streaming: null,
      input_price: null, output_price: null, local: false, preset: null, known_model: null,
      sources: {}, prices_as_of: null, pricing_url: null, note: null, warnings: [],
    },
    ...extra,
  };
}

const free = provider("p1", "Gemini free");
const local = provider("p2", "Ollama", { model: "llama3" });

describe("ProviderForm fallback", () => {
  beforeEach(() => {
    // The form asks the registry about the model; an error just leaves it unknown.
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));
  });
  afterEach(() => vi.restoreAllMocks());

  it("saves the provider to switch to when the quota runs out", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<ProviderForm editing={free} presets={[]} inContainer={false} others={[local]} onSubmit={onSubmit} />);

    const select = screen.getByLabelText("When its quota runs out, switch to");
    expect(select).toHaveTextContent("Nothing (the task stops)");
    await userEvent.click(select);
    await userEvent.click(screen.getByRole("option", { name: "Ollama · llama3" }));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ fallback_provider_id: "p2" }));
  });

  it("is hidden when there is no other provider", () => {
    render(<ProviderForm editing={free} presets={[]} inContainer={false} onSubmit={vi.fn()} />);
    expect(screen.queryByLabelText("When its quota runs out, switch to")).not.toBeInTheDocument();
  });
});
