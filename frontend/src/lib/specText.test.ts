import { describe, expect, it } from "vitest";
import { specBlocks } from "./specText";

describe("specBlocks", () => {
  it("reads headings, lists with check marks and numbered tasks with their files", () => {
    const blocks = specBlocks(
      "# Export\n\n## Acceptance criteria\n\n- [ ] Fast\n- [x] Complete\n\n1. **Write tests** first\n   Files: a.ts\n2. Build",
    );

    expect(blocks).toEqual([
      { kind: "heading", level: 1, text: "Export" },
      { kind: "heading", level: 2, text: "Acceptance criteria" },
      {
        kind: "list",
        isOrdered: false,
        start: 1,
        items: [
          { text: "Fast", depth: 0, checked: false },
          { text: "Complete", depth: 0, checked: true },
        ],
      },
      {
        kind: "list",
        isOrdered: true,
        start: 1,
        items: [
          { text: "**Write tests** first\nFiles: a.ts", depth: 0 },
          { text: "Build", depth: 0 },
        ],
      },
    ]);
  });

  it("keeps text it doesn't know, and code that is never closed", () => {
    expect(specBlocks("| a | b |\n> quoted\n```ts\nconst a = 1;")).toEqual([
      { kind: "text", text: "| a | b |\n> quoted" },
      { kind: "code", text: "const a = 1;" },
    ]);
  });
});
