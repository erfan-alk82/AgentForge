import { describe, expect, it } from "vitest";
import { initHistory, record, redo, undo } from "./history";

describe("history", () => {
  it("undoes and redoes in order", () => {
    let h = initHistory(1);
    h = record(h, 2);
    h = record(h, 3);

    h = undo(h);
    expect(h.present).toBe(2);
    h = undo(h);
    expect(h.present).toBe(1);
    expect(undo(h)).toBe(h);
    h = redo(h);
    expect(h.present).toBe(2);
  });

  it("clears redo after a new change and ignores no-op records", () => {
    let h = record(record(initHistory("a"), "b"), "c");
    h = undo(h);
    h = record(h, "d");

    expect(h.future).toEqual([]);
    expect(h.past).toEqual(["a", "b"]);
    expect(record(h, h.present)).toBe(h);
  });
});
