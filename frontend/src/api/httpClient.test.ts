import { afterEach, describe, expect, it, vi } from "vitest";

import { NotFoundError, type Event } from "./client";
import { HttpChatClient, parseSse } from "./httpClient";

const BASE = "http://backend.test";

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

async function collect<T>(items: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const item of items) out.push(item);
  return out;
}

const frame = (event: Event) => `data: ${JSON.stringify(event)}\n\n`;

describe("parseSse", () => {
  it("reassembles an event split across chunks", async () => {
    expect(await collect(parseSse(streamOf('data: {"a"', ':1}\n', "\n")))).toEqual(['{"a":1}']);
  });

  it("splits two events that arrive in one chunk", async () => {
    expect(await collect(parseSse(streamOf("data: one\n\ndata: two\n\n")))).toEqual(["one", "two"]);
  });

  it("joins multi-line data and skips comments", async () => {
    expect(await collect(parseSse(streamOf(": ping\n\ndata: a\ndata: b\n\n")))).toEqual(["a\nb"]);
  });

  it("drops a trailing unterminated event", async () => {
    expect(await collect(parseSse(streamOf("data: one\n\ndata: cut")))).toEqual(["one"]);
  });
});

describe("HttpChatClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("streams the events of POST /chat", async () => {
    const events: Event[] = [
      { type: "masked", turn_id: "t1", text: "I'm [PERSON_1]" },
      { type: "token", text: "I'm Alice" },
      { type: "masked_reply", text: "I'm [PERSON_1]" },
      { type: "done" },
    ];
    const fetchMock = vi.fn(async () => new Response(streamOf(...events.map(frame))));
    vi.stubGlobal("fetch", fetchMock);

    const received = await collect(new HttpChatClient(BASE).sendMessage({ conversation_id: "c1", text: "I'm Alice" }));

    expect(received).toEqual(events);
    expect(fetchMock).toHaveBeenCalledWith(`${BASE}/chat`, expect.objectContaining({ method: "POST", body: '{"conversation_id":"c1","text":"I\'m Alice"}' }));
  });

  it("posts a draft to the preview endpoint", async () => {
    const preview = { spans: [], masked: "hi" };
    const fetchMock = vi.fn(async () => Response.json(preview));
    vi.stubGlobal("fetch", fetchMock);

    const result = await new HttpChatClient(BASE).previewMessage("c1", { text: "hi", keep_clear: ["apple"] });

    expect(result).toEqual(preview);
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/conversations/c1/preview`,
      expect.objectContaining({ method: "POST", body: '{"text":"hi","keep_clear":["apple"]}' }),
    );
  });

  it("throws NotFoundError for an unknown conversation", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"Unknown conversation"}', { status: 404 })));

    await expect(new HttpChatClient(BASE).getConversation("nope")).rejects.toBeInstanceOf(NotFoundError);
  });

  it("lists conversations and deletes one", async () => {
    const summaries = [{ id: "c1", title: "Hi [PERSON_1]", updated_at: "2026-10-24T12:00:00Z", turn_count: 1 }];
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "DELETE" ? new Response(null, { status: 204 }) : Response.json(summaries),
    );
    vi.stubGlobal("fetch", fetchMock);
    const http = new HttpChatClient(BASE);

    expect(await http.listConversations()).toEqual(summaries);
    await http.deleteConversation("c1");
    expect(fetchMock).toHaveBeenLastCalledWith(`${BASE}/conversations/c1`, { method: "DELETE" });
  });

  it("throws NotFoundError when deleting an unknown conversation", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"Unknown conversation"}', { status: 404 })));

    await expect(new HttpChatClient(BASE).deleteConversation("nope")).rejects.toBeInstanceOf(NotFoundError);
  });

  it("throws on other failures", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("boom", { status: 500, statusText: "Internal Server Error" })));

    await expect(new HttpChatClient(BASE).createConversation()).rejects.toThrow("500 Internal Server Error");
  });
});
