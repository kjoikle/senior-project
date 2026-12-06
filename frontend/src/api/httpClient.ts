// Real backend client: the endpoints in backend/privacy_layer/api.py. Switch to
// it with VITE_API_MODE=http.

import type {
  AppSettings,
  ChatClient,
  ChatRequest,
  ConversationCreated,
  ConversationSummary,
  ConversationView,
  Event,
  InferenceReport,
  MaskPreview,
  PreviewRequest,
} from "./client";
import { NotFoundError } from "./client";

export class HttpChatClient implements ChatClient {
  constructor(private readonly baseUrl: string) {}

  async health(): Promise<boolean> {
    try {
      return (await fetch(`${this.baseUrl}/health`)).ok;
    } catch {
      return false;
    }
  }

  async getSettings(): Promise<AppSettings> {
    const res = await fetch(`${this.baseUrl}/settings`);
    await ensureOk(res);
    return (await res.json()) as AppSettings;
  }

  async listConversations(): Promise<ConversationSummary[]> {
    const res = await fetch(`${this.baseUrl}/conversations`);
    await ensureOk(res);
    return (await res.json()) as ConversationSummary[];
  }

  async createConversation(): Promise<ConversationCreated> {
    const res = await fetch(`${this.baseUrl}/conversations`, { method: "POST" });
    await ensureOk(res);
    return (await res.json()) as ConversationCreated;
  }

  async getConversation(id: string): Promise<ConversationView> {
    const res = await fetch(`${this.baseUrl}/conversations/${encodeURIComponent(id)}`);
    await ensureOk(res);
    return (await res.json()) as ConversationView;
  }

  async deleteConversation(id: string): Promise<void> {
    const res = await fetch(`${this.baseUrl}/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
    await ensureOk(res);
  }

  async getInferences(conversationId: string, signal?: AbortSignal): Promise<InferenceReport> {
    const res = await fetch(`${this.baseUrl}/conversations/${encodeURIComponent(conversationId)}/inferences`, { signal });
    await ensureOk(res);
    return (await res.json()) as InferenceReport;
  }

  async previewMessage(conversationId: string, request: PreviewRequest, signal?: AbortSignal): Promise<MaskPreview> {
    const res = await fetch(`${this.baseUrl}/conversations/${encodeURIComponent(conversationId)}/preview`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(request),
      signal,
    });
    await ensureOk(res);
    return (await res.json()) as MaskPreview;
  }

  async *sendMessage(request: ChatRequest, signal?: AbortSignal): AsyncIterable<Event> {
    // EventSource can't POST, so read the SSE body off a plain fetch.
    const res = await fetch(`${this.baseUrl}/chat`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(request),
      signal,
    });
    await ensureOk(res);
    if (!res.body) throw new Error("POST /chat returned no body");
    for await (const data of parseSse(res.body)) {
      yield JSON.parse(data) as Event;
    }
  }
}

async function ensureOk(res: Response): Promise<void> {
  if (res.ok) return;
  if (res.status === 404) throw new NotFoundError(await res.text());
  throw new Error(`${res.status} ${res.statusText}`.trim());
}

/** Yields the `data` payload of each server-sent event in `body`. Events may be
 * split across chunks or share one. Comments and data-less events are skipped. */
export async function* parseSse(body: ReadableStream<Uint8Array>): AsyncIterable<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      // The backend frames events with "\n\n" only (api.py::_sse).
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let end: number;
      while ((end = buffer.indexOf("\n\n")) !== -1) {
        const data = dataOf(buffer.slice(0, end));
        buffer = buffer.slice(end + 2);
        if (data !== null) yield data;
      }
      if (done) return; // A trailing unterminated event is incomplete; drop it.
    }
  } finally {
    // Stops the download if the caller stopped iterating early.
    await reader.cancel().catch(() => {});
  }
}

function dataOf(event: string): string | null {
  const lines = event
    .split("\n")
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).replace(/^ /, ""));
  return lines.length ? lines.join("\n") : null;
}
