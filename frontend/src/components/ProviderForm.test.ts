import { describe, expect, it } from "vitest";
import type { ProviderCapabilities } from "../api/types";
import { formatPrice, formatTokens, mergeCapabilities } from "./Capabilities";
import { EMPTY_DRAFT, parseCapabilities, presetBaseUrl, toDraft, validate } from "./ProviderForm";

const OLLAMA = { base_url: "http://localhost:11434/v1" };
const OPENAI = { base_url: "https://api.openai.com/v1" };

function caps(overrides: Partial<ProviderCapabilities> = {}): ProviderCapabilities {
  return {
    context_window: null,
    max_output_tokens: null,
    tool_calling: null,
    vision: null,
    streaming: null,
    input_price: null,
    output_price: null,
    local: false,
    preset: null,
    known_model: null,
    sources: {},
    prices_as_of: null,
    pricing_url: null,
    note: null,
    warnings: [],
    ...overrides,
  };
}

describe("presetBaseUrl", () => {
  it("points local presets at the Docker host when running in a container", () => {
    expect(presetBaseUrl(OLLAMA, true)).toBe("http://host.docker.internal:11434/v1");
    expect(presetBaseUrl(OLLAMA, false)).toBe("http://localhost:11434/v1");
    expect(presetBaseUrl(OPENAI, true)).toBe("https://api.openai.com/v1");
  });
});

describe("validate", () => {
  it("lets LiteLLM go without a base URL but checks it when given", () => {
    expect(validate("Gemini", "", "gemini/gemini-2.0-flash", "litellm").base_url).toBeUndefined();
    expect(validate("Gemini", "ftp://x", "gemini/gemini-2.0-flash", "litellm").base_url).toBeDefined();
    expect(validate("OpenAI", "", "gpt-4.1-mini", "openai_compatible").base_url).toBeDefined();
  });
});

describe("parseCapabilities", () => {
  it("turns empty fields into unknown and checks numbers", () => {
    expect(parseCapabilities(EMPTY_DRAFT)).toEqual({
      context_window: null,
      tool_calling: null,
      vision: null,
      input_price: null,
      output_price: null,
    });
    expect(parseCapabilities({ ...EMPTY_DRAFT, tool_calling: "no", context_window: "8192", input_price: "0.5" }))
      .toMatchObject({ tool_calling: false, context_window: 8192, input_price: 0.5 });
    expect(typeof parseCapabilities({ ...EMPTY_DRAFT, context_window: "1.5" })).toBe("string");
    expect(typeof parseCapabilities({ ...EMPTY_DRAFT, output_price: "-1" })).toBe("string");
    expect(typeof parseCapabilities({ ...EMPTY_DRAFT, input_price: "abc" })).toBe("string");
  });

  it("round-trips saved values through the draft", () => {
    const saved = { context_window: 32768, max_output_tokens: null, tool_calling: true, vision: false, streaming: null, input_price: 0, output_price: null };
    expect(parseCapabilities(toDraft(saved))).toMatchObject({ context_window: 32768, tool_calling: true, vision: false, input_price: 0 });
  });
});

describe("capability display", () => {
  it("formats tokens and prices, and says local models cost nothing", () => {
    expect(formatTokens(1_000_000)).toBe("1M");
    expect(formatTokens(131_072)).toBe("131K");
    expect(formatPrice(caps({ input_price: 2, output_price: 10 }))).toBe("$2 in · $10 out per 1M tokens");
    expect(formatPrice(caps({ local: true, input_price: 0, output_price: 0 }))).toBe("No API cost (local)");
    expect(formatPrice(caps({ input_price: 2 }))).toBeNull();
  });

  it("lets the user's values win and recomputes warnings", () => {
    const resolved = caps({ tool_calling: true, context_window: 128_000 });
    const merged = mergeCapabilities(resolved, { tool_calling: false, context_window: 8_000, vision: null });
    expect(merged.tool_calling).toBe(false);
    expect(merged.sources.tool_calling).toBe("override");
    expect(merged.vision).toBeNull();
    expect(merged.warnings).toHaveLength(2);
    expect(mergeCapabilities(resolved, {}).warnings).toEqual([]);
  });
});
