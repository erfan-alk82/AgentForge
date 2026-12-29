import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PackageNeeds } from "./PackageNeeds";

describe("what a package needs", () => {
  it("lists what is missing and shows nothing otherwise", () => {
    const { rerender } = render(<PackageNeeds missing={[]} />);
    expect(screen.queryByRole("status")).toBeNull();

    rerender(<PackageNeeds missing={[{ kind: "MCP server", name: "tickets", detail: "Not added" }]} />);

    expect(screen.getByRole("status").textContent).toContain("MCP server tickets: Not added");
  });
});
