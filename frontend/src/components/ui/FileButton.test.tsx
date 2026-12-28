import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FileButton } from "./FileButton";

function setup(disabled = false) {
  const onPick = vi.fn();
  const { container } = render(
    <FileButton onPick={onPick} disabled={disabled}>
      Open a file
    </FileButton>,
  );
  return { onPick, input: container.querySelector("input") as HTMLInputElement };
}

describe("FileButton", () => {
  it("opens the file dialog from the keyboard", async () => {
    const { input } = setup();
    const open = vi.spyOn(input, "click");

    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Open a file" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");

    expect(open).toHaveBeenCalledTimes(1);
  });

  it("hands over the file and clears the field so the same file can be picked again", async () => {
    const { onPick, input } = setup();
    const file = new File(["{}"], "package.json");

    await userEvent.upload(input, file);
    expect(input.value).toBe("");
    await userEvent.upload(input, file);

    expect(onPick.mock.calls).toEqual([[file], [file]]);
  });

  it("can be disabled", () => {
    setup(true);
    expect(screen.getByRole("button", { name: "Open a file" })).toBeDisabled();
  });
});
