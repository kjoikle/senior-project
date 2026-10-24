// In-browser fake backend. Behaves like the planned HTTP API: owns the
// conversations, streams events for a turn, and commits the turn only after
// `done`. Conversations persist in sessionStorage so reloads rehydrate.

import type {
  ChatClient,
  ChatRequest,
  ConversationCreated,
  ConversationView,
  Event,
  InferenceReport,
  MaskPreview,
  PreviewRequest,
} from "./client";
import { NotFoundError } from "./client";
import {
  DEMO_CONVERSATION_ID,
  SCRIPTED_TURN,
  SEED_INFERENCES,
  previewForMock,
  seedConversation,
  unmaskForMock,
} from "./mock/fixtures";

const STORAGE_KEY = "privacy-layer:mock-conversations";

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (ms <= 0) return resolve();
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(signal.reason);
    });
  });

function newId(): string {
  return globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2);
}

export class MockChatClient implements ChatClient {
  private readonly delayMs: number;
  private conversations: Map<string, ConversationView>;

  constructor({ delayMs = 30 }: { delayMs?: number } = {}) {
    this.delayMs = delayMs;
    this.conversations = this.load();
    if (!this.conversations.has(DEMO_CONVERSATION_ID)) {
      this.conversations.set(DEMO_CONVERSATION_ID, seedConversation());
    }
  }

  async health(): Promise<boolean> {
    return true;
  }

  async createConversation(): Promise<ConversationCreated> {
    const id = newId();
    this.conversations.set(id, { id, turns: [], entity_counts: {}, kept_clear: [] });
    this.persist();
    return { id };
  }

  async getConversation(id: string): Promise<ConversationView> {
    await sleep(this.delayMs * 5);
    const view = this.conversations.get(id);
    if (!view) throw new NotFoundError(`Unknown conversation ${id}`);
    return structuredClone(view);
  }

  // Like the real endpoint, slow: a local model reads the whole conversation.
  async getInferences(conversationId: string, signal?: AbortSignal): Promise<InferenceReport> {
    const view = this.conversations.get(conversationId);
    if (!view) throw new NotFoundError(`Unknown conversation ${conversationId}`);
    await sleep(this.delayMs * 40, signal);
    const seeded = conversationId === DEMO_CONVERSATION_ID ? seedConversation().turns.length : 0;
    const inferences = conversationId === DEMO_CONVERSATION_ID ? structuredClone(SEED_INFERENCES) : [];
    if (view.turns.length > seeded) inferences.push(SCRIPTED_TURN.inference);
    return { inferences, turn_count: view.turns.length };
  }

  async previewMessage(conversationId: string, request: PreviewRequest, signal?: AbortSignal): Promise<MaskPreview> {
    if (!this.conversations.has(conversationId)) throw new NotFoundError(`Unknown conversation ${conversationId}`);
    await sleep(this.delayMs * 3, signal);
    return previewForMock(request.text, request.keep_clear ?? []);
  }

  // The scripted reply ignores keep_clear; only the preview reflects it.
  async *sendMessage(request: ChatRequest, signal?: AbortSignal): AsyncIterable<Event> {
    const view = this.conversations.get(request.conversation_id);
    if (!view) {
      yield { type: "error", message: `Unknown conversation ${request.conversation_id}` };
      return;
    }
    const turnId = newId();
    const { userMasked, replyMasked, findings } = SCRIPTED_TURN;

    yield { type: "masked", turn_id: turnId, text: userMasked };
    await sleep(this.delayMs * 10, signal);

    // Stream the clear reply word by word; findings land partway through,
    // like the real risk branch that runs concurrently with tokens.
    const words = unmaskForMock(replyMasked).split(/(?<=\s)/);
    const findingsAt = Math.floor(words.length / 3);
    for (const [i, word] of words.entries()) {
      if (i === findingsAt) {
        for (const finding of findings) yield { type: "finding", finding };
      }
      yield { type: "token", text: word };
      await sleep(this.delayMs, signal);
    }
    yield { type: "masked_reply", text: replyMasked };

    // Commit only after the whole turn succeeded.
    view.turns.push({
      id: turnId,
      user: { role: "user", clear: request.text, masked: userMasked },
      assistant: { role: "assistant", clear: unmaskForMock(replyMasked), masked: replyMasked },
      findings: [...findings],
      unrestored: [],
      kept_clear: [],
      risk_unavailable: false,
    });
    for (const [type, n] of Object.entries(SCRIPTED_TURN.newEntities)) {
      view.entity_counts[type] = (view.entity_counts[type] ?? 0) + n;
    }
    this.persist();
    yield { type: "done" };
  }

  private load(): Map<string, ConversationView> {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (raw) return new Map(Object.entries(JSON.parse(raw) as Record<string, ConversationView>));
    } catch {
      // Storage unavailable or corrupt: start fresh.
    }
    return new Map();
  }

  private persist(): void {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(Object.fromEntries(this.conversations)));
    } catch {
      // Best effort; the mock still works in memory.
    }
  }
}
