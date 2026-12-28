import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { AgentPackages } from "./AgentPackages";

describe("AgentPackages", () => {
  beforeEach(() => {
    vi.spyOn(api, "listPackages").mockResolvedValue([]);
    vi.spyOn(api, "packageHub").mockResolvedValue({ packages: [] } as unknown as Awaited<
      ReturnType<typeof api.packageHub>
    >);
  });
  afterEach(() => vi.restoreAllMocks());

  it("explains what a package is while none is installed", async () => {
    render(<AgentPackages agents={[]} providers={[]} onChanged={vi.fn()} />);
    expect(await screen.findByText("No packages yet")).toBeInTheDocument();
  });

  it("reviews a file from this computer and shows why it failed", async () => {
    const preview = vi.spyOn(api, "previewPackage").mockRejectedValue(new Error("Not a package"));
    const { container } = render(<AgentPackages agents={[]} providers={[]} onChanged={vi.fn()} />);
    await screen.findByText("No packages yet");

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(['{"name":"demo"}'], "demo.json", { type: "application/json" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Not a package");
    expect(preview).toHaveBeenCalledWith({ document: '{"name":"demo"}' });
  });
});
