import { afterEach, describe, expect, it, vi } from "vitest";
import { openEventSource, REOPEN_MAX_MS, REOPEN_MS } from "./eventSource";

class FakeSource extends EventTarget {
  static CLOSED = 2;
  static opened: FakeSource[] = [];
  readyState = 0;
  close = vi.fn(() => {
    this.readyState = FakeSource.CLOSED;
  });
  constructor(readonly url: string) {
    super();
    FakeSource.opened.push(this);
  }
  fail(readyState: number) {
    this.readyState = readyState;
    this.dispatchEvent(new Event("error"));
  }
}

function setup() {
  FakeSource.opened = [];
  vi.useFakeTimers();
  vi.stubGlobal("EventSource", FakeSource);
  return openEventSource("/events", () => {});
}

describe("openEventSource", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("opens a new stream after the browser gave up", () => {
    setup();
    FakeSource.opened[0].fail(FakeSource.CLOSED);
    vi.advanceTimersByTime(REOPEN_MS);
    expect(FakeSource.opened).toHaveLength(2);
  });

  it("waits longer each time, up to a limit, and starts over once it connects", () => {
    setup();
    const last = () => FakeSource.opened[FakeSource.opened.length - 1];
    const reopensAfter = (wait: number) => {
      const before = FakeSource.opened.length;
      last().fail(FakeSource.CLOSED);
      vi.advanceTimersByTime(wait - 1);
      expect(FakeSource.opened).toHaveLength(before);
      vi.advanceTimersByTime(1);
      expect(FakeSource.opened).toHaveLength(before + 1);
    };
    for (const wait of [REOPEN_MS, 6_000, 12_000, 24_000, REOPEN_MAX_MS, REOPEN_MAX_MS]) {
      reopensAfter(wait);
    }
    last().dispatchEvent(new Event("open"));
    reopensAfter(REOPEN_MS);
  });

  it("leaves a stream that is reconnecting by itself alone", () => {
    setup();
    FakeSource.opened[0].fail(0);
    vi.advanceTimersByTime(REOPEN_MS);
    expect(FakeSource.opened).toHaveLength(1);
  });

  it("does not reopen when a listener closed it on the same error", () => {
    FakeSource.opened = [];
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", FakeSource);
    const close: () => void = openEventSource("/events", (source) => {
      source.addEventListener("error", () => close());
    });
    FakeSource.opened[0].fail(0);
    vi.advanceTimersByTime(REOPEN_MS);
    expect(FakeSource.opened).toHaveLength(1);
  });

  it("does not reopen after it was closed", () => {
    const close = setup();
    FakeSource.opened[0].fail(FakeSource.CLOSED);
    close();
    vi.advanceTimersByTime(REOPEN_MS);
    expect(FakeSource.opened).toHaveLength(1);
  });
});
