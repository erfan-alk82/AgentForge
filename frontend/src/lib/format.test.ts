import { describe, expect, it } from "vitest";
import { modelLabel } from "./format";

describe("modelLabel", () => {
  it("shows the connection and its model", () => {
    expect(modelLabel("Local", "example-model:7b")).toBe("Local · example-model:7b");
  });

  it("shows the name once when the connection is named after its model", () => {
    expect(modelLabel("Example-Lab/Model-1 ", "example-lab/model-1")).toBe("Example-Lab/Model-1");
  });

  it("leaves out a missing part", () => {
    expect(modelLabel("", "example-model")).toBe("example-model");
    expect(modelLabel("Local", "")).toBe("Local");
    expect(modelLabel("", "")).toBe("");
  });
});
