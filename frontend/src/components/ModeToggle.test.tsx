import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ModeToggle } from "./ModeToggle";

describe("ModeToggle", () => {
  it("is a labelled radio group that explains the selected mode", async () => {
    const onChange = vi.fn();
    render(<ModeToggle value="single" onChange={onChange} />);

    expect(screen.getByRole("group", { name: "Agents" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /single agent/i })).toBeChecked();
    expect(screen.getByText(/one agent does the task/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("radio", { name: /team/i }));

    expect(onChange).toHaveBeenCalledWith("team");
  });
});
