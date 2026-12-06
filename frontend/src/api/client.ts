// The whole surface the UI uses to talk to the backend. Components and hooks
// depend on this interface and the generated types, never on an implementation.

import type {
  AppSettings,
  ChatRequest,
  ConversationCreated,
  ConversationSummary,
  ConversationView,
  InferenceReport,
  MaskPreview,
  PreviewRequest,
  WireTypes,
} from "./types.gen";

export type { AppSettings, ChatRequest, ConversationCreated, ConversationSummary, ConversationView, InferenceReport, MaskPreview, PreviewRequest };
export type {
  Finding,
  Inference,
  MessageView,
  PreviewSpan,
  TurnView,
} from "./types.gen";

/** One SSE event from POST /chat. Narrow on `type`. */
export type Event = Extract<WireTypes, { type: string }>;

export class NotFoundError extends Error {}

export interface ChatClient {
  health(): Promise<boolean>;
  /** GET /settings: what the backend was started with (e.g. whether the
   * decision detector is wired, so the smart-masking switch applies). */
  getSettings(): Promise<AppSettings>;
  /** GET /conversations: conversations with at least one turn, most recently
   * active first. Titles are masked text. */
  listConversations(): Promise<ConversationSummary[]>;
  /** POST /conversations */
  createConversation(): Promise<ConversationCreated>;
  /** GET /conversations/{id}. Throws NotFoundError for an unknown id. */
  getConversation(id: string): Promise<ConversationView>;
  /** DELETE /conversations/{id}. Throws NotFoundError for an unknown id; the
   * backend refuses while a reply is streaming. */
  deleteConversation(id: string): Promise<void>;
  /** POST /conversations/{id}/preview: what masking would do with a draft.
   * A dry run; nothing is committed. Throws NotFoundError for an unknown id. */
  /** GET /conversations/{id}/inferences: what could be inferred from the whole
   * masked conversation. Computed on demand by a local model, so it can take a
   * while; cached until the next turn. Throws NotFoundError for an unknown id. */
  getInferences(conversationId: string, signal?: AbortSignal): Promise<InferenceReport>;
  previewMessage(conversationId: string, request: PreviewRequest, signal?: AbortSignal): Promise<MaskPreview>;
  /** POST /chat. Yields events until `done` or `error`. */
  sendMessage(request: ChatRequest, signal?: AbortSignal): AsyncIterable<Event>;
}
