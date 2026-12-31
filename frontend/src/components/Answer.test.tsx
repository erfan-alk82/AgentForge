import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Answer } from "./Answer";

it("isolates mixed prose, quotes, lists, links, literal paths and table cells", () => {
  render(<Answer text={"سلام\n\n> متن\n\n- مورد\n\n|نام|Name|\n|---|---|\n|یک|One|\n\n[وب](https://example.org) `C:\\temp\\a`\n\n```diff\n+ سلام\n```"} />);
  for (const label of ["سلام", "متن", "مورد", "نام", "Name", "یک", "One", "وب"]) {
    expect(screen.getByText(label)).toHaveAttribute("dir", "auto");
  }
  expect(screen.getByText("C:\\temp\\a")).toHaveAttribute("dir", "ltr");
  expect(screen.getByText("+ سلام").closest("pre")).toHaveAttribute("dir", "ltr");
});

it("does not embed remote images or executable model markup", () => {
  const { container } = render(<Answer text="![متن](https://example.org/a) <script>x()</script> [x](javascript:test)" />);
  expect(container.querySelector("img,script,a")).toBeNull();
});
