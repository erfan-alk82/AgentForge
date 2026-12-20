import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run } from "../../api/types";
import type { Resource } from "../../hooks/useResource";
import { findOptions } from "../QuickSwitcher";
import { Sidebar } from "../Sidebar";
import { addUploads, previewUrl } from "../TaskAttachments";
import { CharCount } from "./CharCount";
import { ClearButton } from "./ClearButton";
import { CopyButton } from "./CopyButton";
import { PasswordInput } from "./PasswordInput";
import { Select } from "./Select";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("CopyButton", () => {
  it("copies the text and says so", async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    render(<CopyButton text="/work/app" what="folder path" />);
    await user.click(screen.getByRole("button", { name: "Copy folder path" }));
    expect(write).toHaveBeenCalledWith("/work/app");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("reports a blocked clipboard", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    render(<CopyButton text="x" what="output" />);
    await user.click(screen.getByRole("button", { name: "Copy output" }));
    expect(await screen.findByRole("button", { name: "Couldn’t copy" })).toBeInTheDocument();
  });
});

describe("PasswordInput", () => {
  it("hides the value until asked", async () => {
    render(
      <>
        <label htmlFor="key">API key</label>
        <PasswordInput id="key" defaultValue="sk-test" />
      </>,
    );
    const input = screen.getByLabelText("API key");
    expect(input).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show value" }));
    expect(input).toHaveAttribute("type", "text");
    await userEvent.click(screen.getByRole("button", { name: "Hide value" }));
    expect(input).toHaveAttribute("type", "password");
  });
});

describe("ClearButton", () => {
  function Field() {
    const [query, setQuery] = useState("");
    return (
      <div>
        <input aria-label="Search" value={query} onChange={(e) => setQuery(e.target.value)} />
        <ClearButton value={query} onClear={() => setQuery("")} />
      </div>
    );
  }

  it("appears once there is text, clears it and refocuses the field", async () => {
    render(<Field />);
    expect(screen.queryByRole("button", { name: "Clear search" })).not.toBeInTheDocument();
    const input = screen.getByRole("textbox", { name: "Search" });
    await userEvent.type(input, "login");
    await userEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(input).toHaveValue("");
    expect(input).toHaveFocus();
  });
});

describe("CharCount", () => {
  it("flags a value close to the limit", () => {
    const { container, rerender } = render(<CharCount length={10} max={100} />);
    expect(container.querySelector(".char-count")).toHaveAttribute("data-near", "false");
    rerender(<CharCount length={95} max={100} />);
    expect(container.querySelector(".char-count")).toHaveAttribute("data-near", "true");
  });
});

describe("Select", () => {
  function Field() {
    const [value, setValue] = useState("a");
    return (
      <div>
        <label htmlFor="choice">Choice</label>
        <Select
          id="choice"
          value={value}
          options={[
            { value: "a", label: "Alpha" },
            { value: "b", label: "Beta" },
            { value: "c", label: "Gamma" },
          ]}
          onChange={setValue}
        />
        <button type="button">Outside</button>
      </div>
    );
  }

  it("opens, selects an option and closes", async () => {
    const user = userEvent.setup();
    render(<Field />);
    const trigger = screen.getByLabelText("Choice");
    expect(trigger).toHaveTextContent("Alpha");

    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("option", { name: "Alpha" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(screen.getByRole("option", { name: "Beta" }));
    expect(trigger).toHaveTextContent("Beta");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("navigates with the keyboard and commits with Enter", async () => {
    const user = userEvent.setup();
    render(<Field />);
    const trigger = screen.getByLabelText("Choice");

    trigger.focus();
    await user.keyboard("{ArrowDown}");
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(trigger).toHaveTextContent("Beta");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it("closes on Escape and on an outside click", async () => {
    const user = userEvent.setup();
    render(<Field />);
    const trigger = screen.getByLabelText("Choice");

    await user.click(trigger);
    await user.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();

    await user.click(trigger);
    await user.click(screen.getByRole("button", { name: "Outside" }));
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
});

describe("findOptions", () => {
  const runs = [{ id: "r1", task: "Fix the login redirect" }] as unknown as Run[];

  it("lists pages when the query is empty", () => {
    const labels = findOptions("", runs).map((o) => o.label);
    expect(labels).toContain("New task");
    expect(labels).toContain("AI providers");
    expect(labels).not.toContain("Fix the login redirect");
  });

  it("finds pages and tasks by text, ignoring case", () => {
    expect(findOptions("SETT", runs).map((o) => o.href)).toEqual(["#/settings"]);
    expect(findOptions("redirect", runs).map((o) => o.href)).toEqual(["#/runs/r1"]);
    expect(findOptions("zzz", runs)).toEqual([]);
  });
});

describe("Sidebar", () => {
  const runs: Resource<Run[]> = {
    data: [],
    error: null,
    loading: false,
    reload: () => Promise.resolve(),
  };

  function renderSidebar(routeName: "new" | "skills", onToggle = vi.fn()) {
    render(
      <Sidebar
        route={{ name: routeName }}
        runs={runs}
        isOpen={false}
        isCollapsed={false}
        onToggleCollapsed={onToggle}
        onClose={() => {}}
      />,
    );
    return onToggle;
  }

  it("asks the app to collapse it", async () => {
    const onToggle = renderSidebar("new");
    await userEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(onToggle).toHaveBeenCalledOnce();
  });

  it("lets a group be folded away", async () => {
    renderSidebar("new");
    const toggle = screen.getByRole("button", { name: "Configure" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps the group with the current page open", () => {
    renderSidebar("skills");
    const toggle = screen.getByRole("button", { name: "Configure" });
    expect(toggle).toBeDisabled();
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });
});

describe("attachments", () => {
  it("keeps the readable files and reports the one that fails", async () => {
    class FakeReader {
      result = "data:text/plain;base64,aGk=";
      error = new Error("unreadable");
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      readAsDataURL(file: File) {
        queueMicrotask(() => (file.name === "bad.txt" ? this.onerror?.() : this.onload?.()));
      }
    }
    vi.stubGlobal("FileReader", FakeReader);
    const good = new File(["hi"], "good.txt");
    const bad = new File(["no"], "bad.txt");
    let result!: Awaited<ReturnType<typeof addUploads>>;
    await act(async () => {
      result = await addUploads([], [bad, good]);
    });
    expect(result.uploads.map((u) => u.name)).toEqual(["good.txt"]);
    expect(result.failed).toEqual([bad]);
    expect(result.error).toBe("Couldn’t read bad.txt.");
  });

  it("previews raster images only", () => {
    const upload = { size: 1, content_base64: "AA==" };
    expect(previewUrl({ ...upload, name: "shot.PNG" })).toBe("data:image/png;base64,AA==");
    expect(previewUrl({ ...upload, name: "vector.svg" })).toBeNull();
    expect(previewUrl({ ...upload, name: "notes.txt" })).toBeNull();
  });
});
