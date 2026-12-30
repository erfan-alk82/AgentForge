import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import type { IssueRef } from "../api/types";
import { IssuePicker } from "./IssuePicker";

function Picker({ first = [] }: { first?: IssueRef[] }) {
  const [issues, setIssues] = useState(first);
  return <IssuePicker issues={issues} onChange={setIssues} />;
}

describe("picking issues", () => {
  it("says why an issue was not added", async () => {
    const user = userEvent.setup();
    render(<Picker />);
    await user.click(screen.getByRole("button", { name: "GitHub issue" }));
    const field = screen.getByLabelText("Issue address or owner/name#12");

    await user.type(field, "nonsense{Enter}");
    expect(field).toHaveAccessibleDescription(/Paste an issue/);

    await user.clear(field);
    await user.type(field, "octo/app#3{Enter}");
    expect(screen.getByText("octo/app#3")).toBeInTheDocument();
    await user.type(field, "octo/app#3{Enter}");
    expect(field).toHaveAccessibleDescription("This issue is already added.");
  });

  it("offers no field once a task has all the issues it can take", () => {
    const first = [1, 2, 3, 4, 5].map((number) => ({ repo: "octo/app", number }));
    render(<Picker first={first} />);

    expect(screen.getByText("A task takes up to 5 issues.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Another issue" })).toBeNull();
  });
});
