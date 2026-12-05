import { describe, expect, it } from "vitest";
import { PRESETS, presetBaseUrl } from "./ProviderForm";

describe("presetBaseUrl", () => {
  it("points local presets at the Docker host when running in a container", () => {
    expect(presetBaseUrl(PRESETS.ollama, true)).toBe("http://host.docker.internal:11434/v1");
    expect(presetBaseUrl(PRESETS.ollama, false)).toBe("http://localhost:11434/v1");
    expect(presetBaseUrl(PRESETS.openai, true)).toBe("https://api.openai.com/v1");
  });
});
