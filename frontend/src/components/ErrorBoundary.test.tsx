import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary";

let broken = true;
function Page() {
  if (broken) throw new Error("boom");
  return <p>Page content</p>;
}

describe("ErrorBoundary", () => {
  afterEach(() => vi.restoreAllMocks());

  it("says what happened and can try the page again", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const user = userEvent.setup();
    render(
      <ErrorBoundary>
        <Page />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("This page stopped working");
    expect(screen.getByRole("link", { name: "Go to New task" })).toBeInTheDocument();

    broken = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(screen.getByText("Page content")).toBeInTheDocument();
  });
});
