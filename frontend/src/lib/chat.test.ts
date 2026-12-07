import { describe, expect, it } from "vitest";
import { splitMessage } from "./chat";

describe("splitMessage", () => {
  it("separates prose and fenced code with its language", () => {
    const parts = splitMessage("Try this:\n```python\nprint(1)\n```\nThat's it.");

    expect(parts).toEqual([
      { kind: "text", text: "Try this:" },
      { kind: "code", language: "python", text: "print(1)" },
      { kind: "text", text: "That's it." },
    ]);
  });

  it("keeps plain text whole and treats an unclosed fence as code", () => {
    expect(splitMessage("hello")).toEqual([{ kind: "text", text: "hello" }]);
    expect(splitMessage("```\nhalf")).toEqual([{ kind: "code", language: "", text: "half" }]);
  });
});
