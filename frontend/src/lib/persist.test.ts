import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { forget, readKept, useKeptState, writeKept } from "./persist";

describe("kept state", () => {
  it("survives unmounting and remounting under the same key", () => {
    const first = renderHook(() => useKeptState("test.task", ""));
    act(() => first.result.current[1]("Write docs"));
    first.unmount();

    const second = renderHook(() => useKeptState("test.task", ""));

    expect(second.result.current[0]).toBe("Write docs");
    forget("test.task");
  });

  it("keeps memory-only values out of sessionStorage", () => {
    writeKept("test.big", [1, 2, 3], { memoryOnly: true });

    expect(readKept("test.big", [])).toEqual([1, 2, 3]);
    expect(sessionStorage.getItem("agentforge.keep.test.big")).toBeNull();
    forget("test.big");
    expect(readKept("test.big", "gone")).toBe("gone");
  });
});
