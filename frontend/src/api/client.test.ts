import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, streamChatMessage } from "./client";

function sse(blocks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const block of blocks) controller.enqueue(encoder.encode(block));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

const message = (role: string, content: string) => ({
  id: role,
  role,
  content,
  created_at: "2026-12-07T10:00:00+00:00",
  input_tokens: 0,
  output_tokens: 0,
});

describe("streamChatMessage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sends JSON and collects pieces split across network chunks", async () => {
    const done = { user: message("user", "سلام"), reply: message("assistant", "Hello!") };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sse([
        'event: delta\ndata: {"text": "Hel"}\n\n',
        'event: delta\ndata: {"te',
        'xt": "lo!"}\n\n',
        `event: done\ndata: ${JSON.stringify(done)}\n\n`,
      ]),
    );
    const pieces: string[] = [];

    const result = await streamChatMessage("c1", "سلام", { onDelta: (t) => pieces.push(t) });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/chats/c1/messages/stream");
    expect((init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init?.body as string)).toEqual({ content: "سلام" });
    expect(pieces).toEqual(["Hel", "lo!"]);
    expect(result.reply.content).toBe("Hello!");
  });

  it("turns an error event into an ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sse(['event: error\ndata: {"code": "provider_billing", "message": "No credit (402)."}\n\n']),
    );

    const promise = streamChatMessage("c1", "hi", { onDelta: () => {} });

    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toThrow("No credit (402).");
  });
});
