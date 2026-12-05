import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DiffView } from "./DiffView";

const DIFF = ["--- a/app.py", "+++ b/app.py", "@@ -1,2 +1,2 @@", " x = 1", "-y = 2", "+y = 3"].join("\n");

describe("DiffView", () => {
  it("summarises and labels added and removed lines", () => {
    render(<DiffView diff={DIFF} />);

    expect(screen.getByText("1 lines added, 1 lines removed")).toBeInTheDocument();
    expect(screen.getByText("+y = 3")).toHaveClass("diff__line--add");
    expect(screen.getByText("-y = 2")).toHaveClass("diff__line--del");
    expect(screen.getByText("+++ b/app.py")).toHaveClass("diff__line--meta");
  });
});
