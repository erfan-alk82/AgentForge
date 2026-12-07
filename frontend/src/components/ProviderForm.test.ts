import { describe, expect, it } from "vitest";
import { PRESETS, presetBaseUrl, validate } from "./ProviderForm";

describe("presetBaseUrl", () => {
  it("points local presets at the Docker host when running in a container", () => {
    expect(presetBaseUrl(PRESETS.ollama, true)).toBe("http://host.docker.internal:11434/v1");
    expect(presetBaseUrl(PRESETS.ollama, false)).toBe("http://localhost:11434/v1");
    expect(presetBaseUrl(PRESETS.openai, true)).toBe("https://api.openai.com/v1");
  });
});

describe("validate", () => {
  it("lets LiteLLM go without a base URL but checks it when given", () => {
    expect(validate("Gemini", "", "gemini/gemini-2.0-flash", "litellm").base_url).toBeUndefined();
    expect(validate("Gemini", "ftp://x", "gemini/gemini-2.0-flash", "litellm").base_url).toBeDefined();
    expect(validate("OpenAI", "", "gpt-4.1-mini", "openai_compatible").base_url).toBeDefined();
  });
});
