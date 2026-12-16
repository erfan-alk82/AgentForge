import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { ConfirmHost } from "./ConfirmHost";
import { ConnectionBanner, LoadError, LoadingState } from "./States";
import { ToastHost } from "./ToastHost";

afterEach(() => vi.restoreAllMocks());

function ask(): Promise<boolean> {
  let answer!: Promise<boolean>;
  act(() => {
    answer = confirmAction({
      message: "Delete the agent “Coder”?",
      confirmLabel: "Delete agent",
      tone: "danger",
    });
  });
  return answer;
}

describe("confirmAction", () => {
  it("resolves true when the user confirms", async () => {
    render(<ConfirmHost />);
    const answer = ask();
    expect(screen.getByText("Delete the agent “Coder”?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete agent" }));
    await expect(answer).resolves.toBe(true);
    expect(screen.queryByText("Delete the agent “Coder”?")).not.toBeInTheDocument();
  });

  it("resolves false on Cancel, which is focused first", async () => {
    render(<ConfirmHost />);
    const answer = ask();
    const cancel = screen.getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveFocus();
    await userEvent.click(cancel);
    await expect(answer).resolves.toBe(false);
  });

  it("declines a second question while one is open", async () => {
    render(<ConfirmHost />);
    const first = ask();
    await expect(ask()).resolves.toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await expect(first).resolves.toBe(false);
  });

  it("declines an open question when the host unmounts", async () => {
    const view = render(<ConfirmHost />);
    const answer = ask();
    view.unmount();
    await expect(answer).resolves.toBe(false);
  });

  it("uses the browser dialog when no host is mounted", async () => {
    const native = vi.spyOn(window, "confirm").mockReturnValue(true);
    await expect(
      confirmAction({ message: "Remove it?", confirmLabel: "Remove" }),
    ).resolves.toBe(true);
    expect(native).toHaveBeenCalledWith("Remove it?");
  });
});

describe("ToastHost", () => {
  it("shows a message and lets the user dismiss it", async () => {
    render(<ToastHost />);
    act(() => toast("Agent deleted"));
    expect(screen.getByText("Agent deleted")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Agent deleted")).not.toBeInTheDocument();
  });

  it("keeps only the newest three", () => {
    render(<ToastHost />);
    act(() => {
      for (const message of ["one", "two", "three", "four"]) toast(message);
    });
    expect(screen.queryByText("one")).not.toBeInTheDocument();
    expect(screen.getByText("four")).toBeInTheDocument();
  });
});

describe("load states", () => {
  it("offers a retry on a failed load", async () => {
    const onRetry = vi.fn();
    render(<LoadError message="The server said no." onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The server said no.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("names what is loading", () => {
    render(<LoadingState label="Loading agents…" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading agents…");
  });

  it("lets the user retry the backend connection", async () => {
    const onRetry = vi.fn();
    render(<ConnectionBanner onRetry={onRetry} />);
    await userEvent.click(screen.getByRole("button", { name: "Try now" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});
