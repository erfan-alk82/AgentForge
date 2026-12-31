import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { MessageBody } from "./ChatView";

it("keeps native direction on streamed prose and isolates code", () => {
  const { container, rerender } = render(<MessageBody text="🌱 ۱۲۳…" />);
  const paragraph = container.querySelector("p");
  const text = "🌱 ۱۲۳… می‌سازیم `foo(1)`\nEnglish\n```sh\nls -l\n```";
  rerender(<MessageBody text={text} />);
  expect(container.querySelector("p")).toBe(paragraph);
  expect(paragraph).toHaveAttribute("dir", "auto");
  expect(paragraph?.textContent).toBe("🌱 ۱۲۳… می‌سازیم foo(1)\nEnglish");
  expect(container.querySelector("code")).toHaveAttribute("dir", "ltr");
  expect(container.querySelector("pre")?.closest("[dir]")).toHaveAttribute("dir", "ltr");
});
