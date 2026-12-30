import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FolderBrowser } from "./FolderBrowser";

const listing = {
  path: "/workspaces",
  parent: null,
  directories: [{ name: "demo", path: "/workspaces/demo" }],
  truncated: false,
};

describe("FolderBrowser", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("uses the workspace handler for the native picker and ignores cancellation", async () => {
    vi.stubGlobal("agentForgeNative", true);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(listing), { headers: { "Content-Type": "application/json" } }),
    );
    const onPick = vi.fn().mockResolvedValue(undefined);
    render(<FolderBrowser isOpen onClose={vi.fn()} onPick={onPick} />);
    await screen.findByRole("button", { name: "Browse on computer" });
    window.dispatchEvent(new CustomEvent("desktop-folder", { detail: null }));
    expect(onPick).not.toHaveBeenCalled();
    window.dispatchEvent(new CustomEvent("desktop-folder", { detail: "/workspaces/demo" }));
    expect(onPick).toHaveBeenCalledWith("/workspaces/demo", "demo", false);
  });

  it("creates a folder without submitting an enclosing form", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(listing), { headers: { "Content-Type": "application/json" } }),
    );
    const onPick = vi.fn().mockResolvedValue(undefined);
    const outerSubmit = vi.fn((event: React.FormEvent) => event.preventDefault());
    render(
      <form onSubmit={outerSubmit}>
        <FolderBrowser isOpen onClose={vi.fn()} onPick={onPick} />
      </form>,
    );

    await screen.findByRole("button", { name: "demo" });
    await userEvent.type(screen.getByLabelText("New folder name"), "greeter-app{Enter}");

    expect(onPick).toHaveBeenCalledWith("/workspaces/greeter-app", "greeter-app", true);
    expect(outerSubmit).not.toHaveBeenCalled();
  });

  it("rejects folder names with path characters", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(listing), { headers: { "Content-Type": "application/json" } }),
    );
    const onPick = vi.fn();
    render(<FolderBrowser isOpen onClose={vi.fn()} onPick={onPick} />);

    await screen.findByRole("button", { name: "demo" });
    await userEvent.type(screen.getByLabelText("New folder name"), "../escape{Enter}");

    expect(onPick).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/folder name/i);
  });
});
