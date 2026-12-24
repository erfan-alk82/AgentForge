import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { tabProps } from "./tabs";

const VALUES = ["one", "two", "three"] as const;

function Tabs() {
  const [tab, setTab] = useState<(typeof VALUES)[number]>("one");
  return (
    <div role="tablist">
      {VALUES.map((value) => (
        <button key={value} {...tabProps(VALUES, value, tab, setTab)}>
          {value}
        </button>
      ))}
    </div>
  );
}

describe("tabProps", () => {
  it("moves and selects with arrows, Home and End, with one tab stop", async () => {
    const user = userEvent.setup();
    render(<Tabs />);
    await user.tab();
    expect(screen.getByRole("tab", { name: "one" })).toHaveFocus();

    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "three" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "three" })).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{Home}{ArrowRight}");
    expect(screen.getByRole("tab", { name: "two" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "one" })).toHaveAttribute("tabindex", "-1");

    await user.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "three" })).toHaveFocus();
  });
});
