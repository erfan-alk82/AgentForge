import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { RECONNECT_MS, useResource } from "./useResource";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

describe("useResource", () => {
  afterEach(() => vi.useRealTimers());

  it("does not let an older answer replace a newer one", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const load = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result } = renderHook(() => useResource<string>(load));
    act(() => void result.current.reload());

    await act(async () => second.resolve("new"));
    await act(async () => first.resolve("old"));

    expect(result.current.data).toBe("new");
  });

  it("tries again by itself after the backend could not be reached", async () => {
    vi.useFakeTimers();
    const load = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new Error(NETWORK_ERROR_MESSAGE))
      .mockResolvedValue("back");
    const { result } = renderHook(() => useResource(load));
    await act(async () => {});
    expect(result.current.error).toBe(NETWORK_ERROR_MESSAGE);

    await act(async () => vi.advanceTimersByTimeAsync(RECONNECT_MS));

    expect(result.current.data).toBe("back");
    expect(result.current.error).toBeNull();
  });
});
