// The whole surface the UI uses to talk to the backend. Components and hooks
// depend on this interface and the generated types, never on an implementation.

import type {
  ChatRequest,
  ConversationCreated,
  ConversationView,
  WireTypes,
} from "./types.gen";

export type { ChatRequest, ConversationCreated, ConversationView };
export type {
  Finding,
  Inference,
  MessageView,
  TurnView,
} from "./types.gen";

/** One SSE event from POST /chat. Narrow on `type`. */
export type Event = Extract<WireTypes, { type: string }>;

export class NotFoundError extends Error {}

export interface ChatClient {
  health(): Promise<boolean>;
  /** POST /conversations */
  createConversation(): Promise<ConversationCreated>;
  /** GET /conversations/{id}. Throws NotFoundError for an unknown id. */
  getConversation(id: string): Promise<ConversationView>;
  /** POST /chat. Yields events until `done` or `error`. */
  sendMessage(request: ChatRequest, signal?: AbortSignal): AsyncIterable<Event>;
}
