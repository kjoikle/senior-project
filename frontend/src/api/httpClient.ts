// Real backend client. Not implemented until the backend's HTTP layer exists
// (handoff build order step 2). Switch to it with VITE_API_MODE=http.

import type { ChatClient, ChatRequest, ConversationCreated, ConversationView, Event } from "./client";

export class HttpChatClient implements ChatClient {
  constructor(private readonly baseUrl: string) {}

  async health(): Promise<boolean> {
    try {
      return (await fetch(`${this.baseUrl}/health`)).ok;
    } catch {
      return false;
    }
  }

  async createConversation(): Promise<ConversationCreated> {
    throw new Error("HttpChatClient.createConversation: not implemented");
  }

  async getConversation(_id: string): Promise<ConversationView> {
    // TODO: GET /conversations/{id}; throw NotFoundError on 404.
    throw new Error("HttpChatClient.getConversation: not implemented");
  }

  // eslint-disable-next-line require-yield
  async *sendMessage(_request: ChatRequest, _signal?: AbortSignal): AsyncIterable<Event> {
    // TODO: POST /chat, parse the SSE body (fetch + ReadableStream, since
    // EventSource can't POST), yield each `data:` line as an Event.
    throw new Error("HttpChatClient.sendMessage: not implemented");
  }
}
